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
from src.retrieval.bm25_utils import carregar_indice_bm25, buscar_bm25

# ==========================================
# 1. FUNÇÕES GENÉRICAS DE BUSCA
# ==========================================

def buscar_generico_faiss(entidades, recursos, query_type, usar_prefixo=True, k=50):
    """Busca vetorial densa (FAISS). Adiciona o prefixo do BGE se solicitado."""
    if query_type == "nome_desc":
        textos = [base.montar_texto_nome_descricao(e, usar_prefixo) for e in entidades]
    elif query_type == "nome":
        textos = [base.montar_texto_nome(e, usar_prefixo) for e in entidades]
    else:
        raise ValueError("query_type inválido.")
        
    return base.buscar_por_textos(textos, recursos, k)

def buscar_generico_bm25(entidades, searcher, query_type, k=50):
    """Busca léxica esparsa (BM25). Nunca usa o prefixo do BGE."""
    if not searcher:
        return [[] for _ in entidades]
        
    if query_type == "nome_desc":
        textos = [base.montar_texto_nome_descricao(e, usar_prefixo=False) for e in entidades]
    elif query_type == "nome":
        textos = [base.montar_texto_nome(e, usar_prefixo=False) for e in entidades]
    else:
        raise ValueError("query_type inválido.")
        
    resultados = []
    for texto in textos:
        if texto:
            cands = buscar_bm25(texto, searcher, top_k=k, retornar_detalhes=False)
            resultados.append(cands)
        else:
            resultados.append([])
    return resultados

def fusionar_listas(res_1, res_2):
    """Intercala duas listas de resultados (Late Fusion)."""
    cand_fundidos = []
    for l1, l2 in zip(res_1, res_2):
        intercalados = [val for pair in zip_longest(l1, l2) for val in pair if val is not None]
        lista_desduplicada = list(dict.fromkeys(intercalados))
        cand_fundidos.append(lista_desduplicada)
    return cand_fundidos

# ==========================================
# 2. MOTOR DESACOPLADO (AGORA COM BM25)
# ==========================================

def executar_lote_desacoplado(caminho_dataset, dataset_module, faiss_path, dict_path, faiss_nomes_path=None, nprobe=256):
    pasta_resultados = os.path.join(raiz_projeto, "resultados", "comparativo_lote")
    os.makedirs(pasta_resultados, exist_ok=True)
    arquivo_cache_llm = os.path.join(pasta_resultados, "cache_extracoes_llm.json")

    print(f"📖 Carregando dataset: {caminho_dataset}")
    adapter = importlib.import_module(dataset_module)
    func_carregar = getattr(adapter, "carregar_dataset_lcquad2", getattr(adapter, "carregar_dataset", None))
    dataset = func_carregar(caminho_dataset)

    # ----------------------------------------------------
    # FASE A: EXTRAÇÃO LLM (CACHE)
    # ----------------------------------------------------
    if os.path.exists(arquivo_cache_llm):
        print(f"\n✅ Cache de extração encontrado! Carregando: {arquivo_cache_llm}")
        with open(arquivo_cache_llm, 'r', encoding='utf-8') as f:
            cache_dados = json.load(f)
    else:
        print("\n🚀 Iniciando Fase A: Extração LLM...")
        cache_dados = []
        prompt_usado = base.PROMPT_EXTRACAO_COM_DESCRICAO

        for idx, item in enumerate(dataset):
            pergunta = item["pergunta"]
            print(f"  🧠 Gerando extração [{idx+1}/{len(dataset)}]: {pergunta}")
            
            prompt_formatado = prompt_usado.format(pergunta=pergunta)
            resposta_llm = utils.chamar_llm(prompt_formatado, "gemma3:12b")
            entidades_json = utils.extrair_json_seguro(resposta_llm).get("entities", [])
            entidades_json = utils.normalizar_entidades_extraidas(entidades_json)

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
    # FASE B: MAPEAMENTO DOS CAMINHOS DOS 4 BANCOS
    # ----------------------------------------------------
    resultados_globais = {
        "1_IDX-Completo_QRY-Completa": [],
        "2_IDX-Completo_QRY-Nome": [],
        "3_IDX-Nomes_QRY-Completa": [],
        "4_IDX-Nomes_QRY-Nome": [],
        "5_Hibrido_Supremo_1_e_4": [],
        "6_Hibrido_IntraDB_1_e_2": [],
        "7_BM25_Completo": [],             # NOVO
        "8_BM25_Nomes": [],                # NOVO
        "9_Hibrido_BM25_FAISS_Nomes": []   # NOVO: O ESTADO DA ARTE!
    }

    path_faiss_completo = str(faiss_path)
    if faiss_nomes_path:
        path_faiss_nomes = str(faiss_nomes_path)
    else:
        path_faiss_nomes = path_faiss_completo.replace("_faiss.faiss", "_nomes_faiss.faiss").replace("_index.faiss", "_index_nomes.faiss")

    # Deduz caminhos do BM25 baseados nos nomes do preparar_base.py
    path_bm25_completo = path_faiss_completo.replace("_faiss.faiss", "_index.bm25").replace("_index.faiss", "_index.bm25")
    path_bm25_nomes = path_faiss_nomes.replace("_faiss.faiss", "_index.bm25").replace("_nomes_faiss.faiss", "_index_nomes.bm25")

    # ----------------------------------------------------
    # B.1: FAISS COMPLETO
    # ----------------------------------------------------
    print("\n📥 Carregando recursos leves (Encoder, Mapping) - Sem JSON gigante...")
    from sentence_transformers import SentenceTransformer
    encoder = SentenceTransformer("BAAI/bge-base-en-v1.5")
    
    caminho_mapping = dict_path.replace(".json", "_mapping.json")
    with open(caminho_mapping, "r", encoding="utf-8") as f:
        lista_uris = json.load(f)

    print(f"\n=======================================================")
    print(f"🟢 B.1 - CARREGANDO FAISS COMPLETO\n{path_faiss_completo}")
    print("=======================================================")
    index_completo = faiss.read_index(path_faiss_completo)
    try: faiss.ParameterSpace().set_index_parameter(index_completo, "nprobe", nprobe)
    except: pass

    recursos = {
        "encoder": encoder, "lista_uris_entidades": lista_uris,
        "index_entidades": index_completo, "dict_textos_entidades": {} 
    }

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        res_strat_1 = buscar_generico_faiss(entidades, recursos, "nome_desc", k=50, usar_prefixo=True)
        res_strat_2 = buscar_generico_faiss(entidades, recursos, "nome", k=50, usar_prefixo=True)
        res_strat_6 = fusionar_listas([l[:25] for l in res_strat_1], [l[:25] for l in res_strat_2])

        resultados_globais["1_IDX-Completo_QRY-Completa"].append(res_strat_1)
        resultados_globais["2_IDX-Completo_QRY-Nome"].append(res_strat_2)
        resultados_globais["6_Hibrido_IntraDB_1_e_2"].append(res_strat_6)

    del recursos["index_entidades"]
    del index_completo
    gc.collect()

    # ----------------------------------------------------
    # B.2: FAISS NOMES
    # ----------------------------------------------------
    print(f"\n=======================================================")
    print(f"🔵 B.2 - CARREGANDO FAISS NOMES\n{path_faiss_nomes}")
    print("=======================================================")
    index_nomes = faiss.read_index(path_faiss_nomes)
    try: faiss.ParameterSpace().set_index_parameter(index_nomes, "nprobe", nprobe)
    except: pass
    recursos["index_entidades"] = index_nomes

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        res_strat_3 = buscar_generico_faiss(entidades, recursos, "nome_desc", k=50, usar_prefixo=False)
        res_strat_4 = buscar_generico_faiss(entidades, recursos, "nome", k=50, usar_prefixo=False)
        
        res_strat_1_cortada = [l[:25] for l in resultados_globais["1_IDX-Completo_QRY-Completa"][idx]]
        res_strat_4_cortada = [l[:25] for l in res_strat_4]
        res_strat_5 = fusionar_listas(res_strat_1_cortada, res_strat_4_cortada)

        resultados_globais["3_IDX-Nomes_QRY-Completa"].append(res_strat_3)
        resultados_globais["4_IDX-Nomes_QRY-Nome"].append(res_strat_4)
        resultados_globais["5_Hibrido_Supremo_1_e_4"].append(res_strat_5)

    del recursos["index_entidades"]
    del index_nomes
    gc.collect()

    # ----------------------------------------------------
    # B.3: BM25 (LÉXICO) E O HÍBRIDO DEFINITIVO
    # ----------------------------------------------------
    print(f"\n=======================================================")
    print(f"🟠 B.3 - CARREGANDO BM25 (BUSCA LÉXICA EXATA)")
    print("=======================================================")
    searcher_completo = carregar_indice_bm25(path_bm25_completo) if os.path.exists(path_bm25_completo) else None
    searcher_nomes = carregar_indice_bm25(path_bm25_nomes) if os.path.exists(path_bm25_nomes) else None

    if not searcher_nomes:
        print("⚠️ Aviso: BM25 Nomes não encontrado. As novas métricas léxicas voltarão vazias.")

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        
        # O BM25 não usa o prefixo "Represent this sentence..."
        res_bm25_comp = buscar_generico_bm25(entidades, searcher_completo, "nome_desc", k=50)
        res_bm25_nomes = buscar_generico_bm25(entidades, searcher_nomes, "nome", k=50)
        
        # 🌟 O ESTADO DA ARTE: BM25 (Match Exato) + FAISS Nomes (Semântica)
        # Cortamos 25 de cada e colocamos o BM25 na frente para garantir que a Somália não perca espaço!
        res_faiss_nomes_cortada = [l[:25] for l in resultados_globais["4_IDX-Nomes_QRY-Nome"][idx]]
        res_bm25_nomes_cortada = [l[:25] for l in res_bm25_nomes]
        res_hibrido_definitivo = fusionar_listas(res_bm25_nomes_cortada, res_faiss_nomes_cortada)

        resultados_globais["7_BM25_Completo"].append(res_bm25_comp)
        resultados_globais["8_BM25_Nomes"].append(res_bm25_nomes)
        resultados_globais["9_Hibrido_BM25_FAISS_Nomes"].append(res_hibrido_definitivo)

    # ----------------------------------------------------
    # FASE C: SALVAMENTO DOS LOGS (.jsonl)
    # ----------------------------------------------------
    print("\n💾 Escrevendo os 9 arquivos de log (AGORA COM BM25!)...")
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
                    uri: "Description omitted to save RAM." 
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

    print(f"\n✅ Pipeline Estado da Arte finalizado! Todos os 9 logs foram gerados.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset_path", required=True)
    parser.add_argument("--dataset_module", required=True)
    parser.add_argument("--faiss_path", required=True)
    parser.add_argument("--dict_path", required=True)
    parser.add_argument("--faiss_nomes_path", required=False, default=None)
    parser.add_argument("--nprobe", type=int, default=256)
    
    args = parser.parse_args()
    executar_lote_desacoplado(
        args.dataset_path, args.dataset_module, args.faiss_path, args.dict_path,
        args.faiss_nomes_path, args.nprobe
    )