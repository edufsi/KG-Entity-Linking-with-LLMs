import json
import os
import argparse
import importlib
from itertools import zip_longest
import sys
import faiss
import gc

# Garante a importação do src
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

from src.methods import dbo_variants as base
from src.pipeline import utils
from config import DEFAULT_FAISS_PATH

# ==========================================
# 1. FUNÇÕES GENÉRICAS
# ==========================================

def buscar_com_nome_puro(entidades, recursos, k=50):
    """Como a extração não tem descrição, a busca usa estritamente a string do nome."""
    # O seu base.montar_texto_nome já sabe lidar com strings simples graças ao isinstance(entidade, dict)
    textos = [base.montar_texto_nome(e) for e in entidades]
    return base.buscar_por_textos(textos, recursos, k)

def fusionar_listas(res_1, res_2):
    """Intercala duas listas de resultados (Late Fusion)"""
    cand_fundidos = []
    for l1, l2 in zip(res_1, res_2):
        intercalados = [val for pair in zip_longest(l1, l2) for val in pair if val is not None]
        lista_desduplicada = list(dict.fromkeys(intercalados))
        cand_fundidos.append(lista_desduplicada)
    return cand_fundidos

# ==========================================
# 2. MOTOR DESACOPLADO (VERSÃO SEM DESCRIÇÃO)
# ==========================================

def executar_lote_desacoplado(caminho_dataset, dataset_module):
    # Pasta isolada para não misturar com o teste com descrição
    pasta_resultados = os.path.join(raiz_projeto, "resultados", "comparativo_lote_sem_descricao")
    os.makedirs(pasta_resultados, exist_ok=True)
    arquivo_cache_llm = os.path.join(pasta_resultados, "cache_extracoes_llm_sem_descricao.json")

    print(f"📖 Carregando dataset: {caminho_dataset}")
    adapter = importlib.import_module(dataset_module)
    dataset = adapter.carregar_dataset(caminho_dataset)

    # ----------------------------------------------------
    # FASE A: EXTRAÇÃO LLM (CACHE SEM DESCRIÇÃO)
    # ----------------------------------------------------
    if os.path.exists(arquivo_cache_llm):
        print(f"\n✅ Cache de extração encontrado! Carregando: {arquivo_cache_llm}")
        with open(arquivo_cache_llm, 'r', encoding='utf-8') as f:
            cache_dados = json.load(f)
    else:
        print("\n🚀 Iniciando Fase A: Extração LLM (SEM DESCRIÇÕES)...")
        cache_dados = []
        prompt_usado = base.PROMPT_EXTRACAO_SEM_DESCRICAO

        for idx, item in enumerate(dataset):
            pergunta = item["pergunta"]
            print(f"  🧠 Gerando extração [{idx+1}/{len(dataset)}]: {pergunta}")
            
            prompt_formatado = prompt_usado.format(pergunta=pergunta)
            resposta_llm = utils.chamar_llm(prompt_formatado, "gemma3:12b")
            entidades_extraidas = utils.extrair_json_seguro(resposta_llm).get("entities", [])
            
            # ==========================================
            # CORREÇÃO: BYPASS DE NORMALIZAÇÃO
            # ==========================================
            # Se a LLM retornar uma lista de strings puras (porque o prompt pediu assim),
            # nós as envelopamos num dicionário para não quebrar o utils.normalizar_entidades_extraidas
            if entidades_extraidas and isinstance(entidades_extraidas[0], str):
                entidades_json = [{"name": str(e).strip(), "description": ""} for e in entidades_extraidas if str(e).strip()]
            else:
                entidades_json = utils.normalizar_entidades_extraidas(entidades_extraidas)

            cache_dados.append({
                "pergunta": pergunta,
                "prompt_enviado": prompt_formatado,
                "resposta_bruta_llm": resposta_llm,
                "entidades_geradas": entidades_json 
            })

        print(f"💾 Salvando cache de extrações em: {arquivo_cache_llm}")
        with open(arquivo_cache_llm, 'w', encoding='utf-8') as f:
            json.dump(cache_dados, f, ensure_ascii=False, indent=2)

    # ----------------------------------------------------
    # FASE B: RECUPERAÇÃO (SÃO APENAS 3 ESTRATÉGIAS AGORA)
    # ----------------------------------------------------
    resultados_globais = {
        "1_IDX-Completo_SEM_DESC_LLM": [],
        "2_IDX-Nomes_SEM_DESC_LLM": [],
        "3_Hibrido_Indices_1_e_2_SEM_DESC_LLM": []
    }

    # IDENTIFICA CAMINHOS DOS BANCOS
    path_faiss_completo = str(DEFAULT_FAISS_PATH)
    if "_faiss.faiss" in path_faiss_completo:
        path_faiss_nomes = path_faiss_completo.replace("_faiss.faiss", "_nomes_faiss.faiss")
    else:
        path_faiss_nomes = path_faiss_completo.replace("_index.faiss", "_index_nomes.faiss")

    print("\n📥 Carregando recursos leves (Encoder, Dicionários)...")
    recursos = utils.carregar_recursos_padrao({"modelo_llm": "gemma3:12b", "usar_cache_de": None})
    
    # ----------------------------------------------------
    # B.1: FAISS COMPLETO
    # ----------------------------------------------------
    print("\n=======================================================")
    print(f"🟢 B.1 - BUSCANDO NO FAISS COMPLETO\n{path_faiss_completo}")
    print("=======================================================")
    # O FAISS Completo já está na memória via carregar_recursos_padrao

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        res_strat_1 = buscar_com_nome_puro(entidades, recursos, k=50)
        resultados_globais["1_IDX-Completo_SEM_DESC_LLM"].append(res_strat_1)

    print("\n🧹 Descarregando FAISS Completo da memória RAM...")
    del recursos["index_entidades"]
    gc.collect()

    # ----------------------------------------------------
    # B.2: FAISS NOMES E HÍBRIDO
    # ----------------------------------------------------
    print("\n=======================================================")
    print(f"🔵 B.2 - BUSCANDO NO FAISS NOMES\n{path_faiss_nomes}")
    print("=======================================================")
    if not os.path.exists(path_faiss_nomes):
        print("❌ ERRO: Índice FAISS de nomes não encontrado.")
        sys.exit(1)
        
    recursos["index_entidades"] = faiss.read_index(path_faiss_nomes)

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        
        # Busca no banco de Nomes
        res_strat_2 = buscar_com_nome_puro(entidades, recursos, k=50)
        
        # Híbrido: Junta os 25 primeiros do FAISS Completo com os 25 primeiros do FAISS Nomes
        res_strat_1_cortada = [l[:25] for l in resultados_globais["1_IDX-Completo_SEM_DESC_LLM"][idx]]
        res_strat_2_cortada = [l[:25] for l in res_strat_2]
        res_strat_3 = fusionar_listas(res_strat_1_cortada, res_strat_2_cortada)

        resultados_globais["2_IDX-Nomes_SEM_DESC_LLM"].append(res_strat_2)
        resultados_globais["3_Hibrido_Indices_1_e_2_SEM_DESC_LLM"].append(res_strat_3)

    # ----------------------------------------------------
    # FASE C: SALVAMENTO DOS LOGS (.jsonl)
    # ----------------------------------------------------
    print("\n💾 Escrevendo os 3 arquivos de log...")
    for nome_est, lista_resultados in resultados_globais.items():
        caminho_log = os.path.join(pasta_resultados, f"log_qualitativo_{nome_est}.jsonl")
        
        with open(caminho_log, "w", encoding="utf-8") as f_out:
            for idx, item_cache in enumerate(cache_dados):
                candidatos_recuperados = lista_resultados[idx]
                
                candidatos_flat = []
                for sublist in candidatos_recuperados:
                    if isinstance(sublist, list):
                        candidatos_flat.extend(sublist)
                    else:
                        candidatos_flat.append(sublist)
                
                dicionario_corte = {
                    uri: recursos["dict_textos_entidades"].get(uri, "No description available.") 
                    for uri in set(candidatos_flat)
                }

                log_especifico = {
                    "pergunta": item_cache["pergunta"],
                    "etapa_1_extracao": {
                        "prompt_enviado": item_cache["prompt_enviado"],
                        "resposta_bruta_llm": item_cache["resposta_bruta_llm"],
                        "entidades_geradas": item_cache["entidades_geradas"]
                    },
                    "etapa_2_faiss": {
                        "lista_candidatos_recuperados": candidatos_recuperados,
                        "dicionario_contexto_corte": dicionario_corte
                    },
                    "etapa_3_filtragem": None 
                }
                
                f_out.write(json.dumps(log_especifico, ensure_ascii=False) + "\n")

    print(f"\n✅ Pipeline Sem Descrição concluído! 3 logs gerados de forma otimizada.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset_path", required=True, help="Caminho do dataset")
    parser.add_argument("--dataset_module", required=True, help="Ex: src.adapters.qald9")
    args = parser.parse_args()
    
    executar_lote_desacoplado(args.dataset_path, args.dataset_module)