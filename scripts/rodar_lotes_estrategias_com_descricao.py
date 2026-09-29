import json
import os
import argparse
import importlib
from itertools import zip_longest, combinations
import sys
import faiss
import gc

try:
    import ijson
except ImportError:
    print("❌ A biblioteca 'ijson' não está instalada. Execute: pip install ijson")
    sys.exit(1)

# Garante a importação do src
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

from src.methods import dbo_variants as base
from src.pipeline import utils
from src.retrieval.bm25_utils import carregar_indice_bm25, buscar_bm25

# ==========================================
# 1. FUNÇÕES GENÉRICAS DE BUSCA E FUSÃO
# ==========================================

def buscar_generico_faiss(entidades, recursos, query_type, usar_prefixo=True, k=50):
    if query_type == "nome_desc":
        textos = [base.montar_texto_nome_descricao(e, usar_prefixo) for e in entidades]
    elif query_type == "nome":
        textos = [base.montar_texto_nome(e, usar_prefixo) for e in entidades]
    else:
        raise ValueError("query_type inválido.")
    return base.buscar_por_textos(textos, recursos, k)

def buscar_generico_bm25(entidades, searcher, query_type, k=50):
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

def fusionar_listas_multiplas(*resultados_estrategias, k_final=50):
    """Intercala N listas (Late Fusion Round-Robin) e corta no K estipulado."""
    cand_fundidos = []
    for listas_por_entidade in zip(*resultados_estrategias):
        intercalados = [val for group in zip_longest(*listas_por_entidade) for val in group if val is not None]
        lista_desduplicada = list(dict.fromkeys(intercalados))
        cand_fundidos.append(lista_desduplicada[:k_final])
    return cand_fundidos

# ==========================================
# 2. MOTOR DESACOPLADO (COM DESCRIÇÃO)
# ==========================================

def executar_lote_desacoplado(
    caminho_dataset, 
    dataset_module, 
    faiss_completo_path, 
    faiss_nomes_path, 
    bm25_completo_path, 
    bm25_nomes_path, 
    dict_path, 
    resultados_dir,
    nprobe=256,
    model="gemma3:12b"
):


    pasta_resultados = os.path.join(raiz_projeto, "resultados", resultados_dir)

    print(pasta_resultados)
    os.makedirs(pasta_resultados, exist_ok=True)
    arquivo_cache_llm = os.path.join(pasta_resultados, "cache_extracoes_llm.json")

    print(f"📖 Carregando dataset: {caminho_dataset}")
    adapter = importlib.import_module(dataset_module)
    func_carregar = getattr(adapter, "carregar_dataset_lcquad2", getattr(adapter, "carregar_dataset", None))
    dataset = func_carregar(caminho_dataset)

  # ----------------------------------------------------
    # FASE A: EXTRAÇÃO LLM (CACHE COM DESCRIÇÃO)
    # ----------------------------------------------------

    print(arquivo_cache_llm)
    if os.path.exists(arquivo_cache_llm):
        
        print(f"\n✅ Cache de extração encontrado! Carregando: {arquivo_cache_llm}")
        with open(arquivo_cache_llm, 'r', encoding='utf-8') as f:
            cache_dados = json.load(f)
    else:
        print("\n🚀 Iniciando Fase A: Extração LLM (COM DESCRIÇÕES)...")
        cache_dados = []
        prompt_usado = base.PROMPT_EXTRACAO_COM_DESCRICAO

        for idx, item in enumerate(dataset):
            pergunta = item["pergunta"]
            print(f"  🧠 Gerando extração [{idx+1}/{len(dataset)}]: {pergunta}")
            
            prompt_formatado = prompt_usado.format(pergunta=pergunta)
            resposta_llm = utils.chamar_llm(prompt_formatado, model)

            print(resposta_llm)
            
            # ==========================================
            # CORREÇÃO: PARSING BLINDADO (DEFENSIVO)
            # ==========================================
            json_extraido = utils.extrair_json_seguro(resposta_llm)
            
            if isinstance(json_extraido, list):
                # O LLM enviou a lista diretamente
                entidades_extraidas = json_extraido
            elif isinstance(json_extraido, dict):
                # O LLM respeitou a chave "entities"
                entidades_extraidas = json_extraido.get("entities", [])
            else:
                # O LLM alucinou algo fora do padrão
                entidades_extraidas = []
                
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
    # FASE B: INICIALIZAR DICIONÁRIOS BASE E LER URIS SEGURAS
    # ----------------------------------------------------
    resultados_base = {
        "FC": [], # FAISS Completo
        "FN": [], # FAISS Nomes
        "BC": [], # BM25 Completo
        "BN": []  # BM25 Nomes
    }

    # 🌟 O PULO DO GATO: LER CHAVES DIRETO DO DICIONÁRIO ORIGINAL 🌟
    print(f"\n📥 Extraindo sequencialmente URIs do dicionário principal (Ignorando mapping.json)...")
    print(f"   Lendo de: {dict_path}")
    lista_uris = []
    
    with open(dict_path, 'r', encoding='utf-8') as f:
        # ijson.kvitems puxa (chave, valor). Vamos guardar só a chave para simular a lista do FAISS.
        for uri, _ in ijson.kvitems(f, ''):
            lista_uris.append(uri)
            if len(lista_uris) % 5000000 == 0:
                print(f"     ... {len(lista_uris):,} URIs carregadas na memória ...")
                
    print(f"✅ Sucesso! {len(lista_uris):,} URIs exatas carregadas na ordem original do arquivo.")

    from sentence_transformers import SentenceTransformer
    print("\n📥 Carregando Encoder BGE-1.5...")
    encoder = SentenceTransformer("BAAI/bge-base-en-v1.5")

    # =======================================================
    # B.1 FAISS COMPLETO
    # =======================================================
    print(f"\n=======================================================")
    print(f"🟢 1/4 - RODANDO FAISS COMPLETO\n{faiss_completo_path}")
    print("=======================================================")
    index_completo = faiss.read_index(faiss_completo_path)
    try: faiss.ParameterSpace().set_index_parameter(index_completo, "nprobe", nprobe)
    except: pass

    if index_completo.ntotal != len(lista_uris):
        print(f"⚠️ AVISO: FAISS tem {index_completo.ntotal} vetores, mas o Dicionário tem {len(lista_uris)} URIs. Se a diferença for grande, revise seus dados!")

    recursos = {
        "encoder": encoder, "lista_uris_entidades": lista_uris,
        "index_entidades": index_completo, "dict_textos_entidades": {} 
    }

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        res = buscar_generico_faiss(entidades, recursos, "nome_desc", k=50, usar_prefixo=True)
        resultados_base["FC"].append(res)

    del recursos["index_entidades"]
    del index_completo
    gc.collect()

    # =======================================================
    # B.2 FAISS NOMES
    # =======================================================
    print(f"\n=======================================================")
    print(f"🔵 2/4 - RODANDO FAISS NOMES\n{faiss_nomes_path}")
    print("=======================================================")
    index_nomes = faiss.read_index(faiss_nomes_path)
    try: faiss.ParameterSpace().set_index_parameter(index_nomes, "nprobe", nprobe)
    except: pass
    recursos["index_entidades"] = index_nomes

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        res = buscar_generico_faiss(entidades, recursos, "nome", k=50, usar_prefixo=True)
        resultados_base["FN"].append(res)

    del recursos["index_entidades"]
    del index_nomes
    gc.collect()

    # =======================================================
    # B.3 & B.4 BM25 (COMPLETO E NOMES)
    # =======================================================
    print(f"\n=======================================================")
    print(f"🟠 3/4 e 4/4 - RODANDO BM25 (COMPLETO E NOMES)")
    print(f"BM25 Comp: {bm25_completo_path}")
    print(f"BM25 Nome: {bm25_nomes_path}")
    print("=======================================================")
    searcher_completo = carregar_indice_bm25(bm25_completo_path) if os.path.exists(bm25_completo_path) else None
    searcher_nomes = carregar_indice_bm25(bm25_nomes_path) if os.path.exists(bm25_nomes_path) else None

    for idx, item in enumerate(cache_dados):
        entidades = item["entidades_geradas"]
        res_bc = buscar_generico_bm25(entidades, searcher_completo, "nome_desc", k=50)
        res_bn = buscar_generico_bm25(entidades, searcher_nomes, "nome", k=50)
        
        resultados_base["BC"].append(res_bc)
        resultados_base["BN"].append(res_bn)

    # ----------------------------------------------------
    # FASE C: ABLAÇÃO COMBINATÓRIA (CRUZAMENTO NA RAM)
    # ----------------------------------------------------
    print(f"\n=======================================================")
    print(f"🧬 FASE C - FUSÃO COMBINATÓRIA DAS 15 ESTRATÉGIAS")
    print("=======================================================")
    
    todas_estrategias_geradas = {}
    chaves_base = ["FC", "FN", "BC", "BN"]

    for chave in chaves_base:
        nome_log = f"01_Base_{chave}_K50"
        todas_estrategias_geradas[nome_log] = resultados_base[chave]

    for tamanho in [2, 3, 4]:
        for comb in combinations(chaves_base, tamanho):
            nome_comb = "-".join(comb)
            nome_log = f"{tamanho:02d}_Hibrido_{nome_comb}_K50"
            
            resultados_hibridos = []
            for idx in range(len(cache_dados)):
                listas_para_fundir = [resultados_base[estrategia][idx] for estrategia in comb]
                resultado_fundido = fusionar_listas_multiplas(*listas_para_fundir, k_final=50)
                resultados_hibridos.append(resultado_fundido)
            
            todas_estrategias_geradas[nome_log] = resultados_hibridos
            print(f" ✔️ Gerada estratégia: {nome_log}")

    # ----------------------------------------------------
    # FASE D: SALVAMENTO DOS LOGS (.jsonl)
    # ----------------------------------------------------
    print(f"\n💾 Salvando os {len(todas_estrategias_geradas)} arquivos de log JSONL...")
    for nome_est, lista_resultados in todas_estrategias_geradas.items():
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

    print(f"\n✅ ABLAÇÃO FURIOSA (COM DESCRIÇÃO) CONCLUÍDA! Todos os 15 logs estão prontos.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset_path", required=True)
    parser.add_argument("--dataset_module", required=True)
    
    # Exigindo os 5 caminhos de forma explícita
    parser.add_argument("--faiss_completo_path", required=True)
    parser.add_argument("--faiss_nomes_path", required=True)
    parser.add_argument("--bm25_completo_path", required=True)
    parser.add_argument("--bm25_nomes_path", required=True)
    parser.add_argument("--dict_path", required=True) # Apontar pro .json principal
    
    parser.add_argument("--nprobe", type=int, default=256)

    parser.add_argument("--resultados_dir", required=True)

    parser.add_argument("--model", default="gemma3:12b")

    args = parser.parse_args()
    executar_lote_desacoplado(
        args.dataset_path, 
        args.dataset_module, 
        args.faiss_completo_path, 
        args.faiss_nomes_path,
        args.bm25_completo_path,
        args.bm25_nomes_path,
        args.dict_path, 
        args.resultados_dir,
        args.nprobe,
        args.model
    )


"""
python scripts/rodar_lotes_estrategias_com_descricao.py \
  --dataset_path datasets/qald9/qald-9-test-multilingual.json \
  --dataset_module src.adapters.qald9 \
  --faiss_completo_path /mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_faiss.faiss \
  --faiss_nomes_path /mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_nomes_faiss.faiss \
  --bm25_completo_path /mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_index.bm25 \
  --bm25_nomes_path /mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_index_nomes.bm25 \
  --dict_path /mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities.json \

"""