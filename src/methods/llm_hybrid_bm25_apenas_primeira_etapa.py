import json
import time
from contextlib import contextmanager
from itertools import zip_longest

from src.methods.dbo_variants import PROMPT_EXTRACAO_COM_DESCRICAO
from src.pipeline import utils
from src.retrieval.bm25_utils import buscar_bm25, carregar_indice_bm25
from config import DEFAULT_LUCENE_INDEX_PATH, DEFAULT_FAISS_PATH, DEFAULT_MAPPING_PATH, DEFAULT_ENTITY_JSON

@contextmanager
def medir_tempo(nome_etapa):
    inicio = time.perf_counter()
    yield
    fim = time.perf_counter()
    print(f"⏱️ [{nome_etapa}] levou {fim - inicio:.4f} segundos")

# ==========================================
# 1. IDENTIDADE DO PIPELINE
# ==========================================
def describe_myself():
    return {
        "nome_pipeline": "Hibrido FAISS + BM25 (APENAS RECUPERACAO)",
        "detalhes_metodologia": (
            "Avaliação de Recall. LLM extrai as entidades e descrições. "
            "Fazemos busca FAISS (vetorial) e BM25 (lexical pura). "
            "Os resultados são intercalados 1 a 1 para garantir justiça no Top K. "
            "A etapa 3 de filtragem foi pulada para poupar tokens."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 25, # Traz 25 do FAISS
        "top_k_bm25": 25,  # Traz 25 do BM25 (Totalizando 50)
        "usar_cache_de": None,
        "caminho_lucene": str(DEFAULT_LUCENE_INDEX_PATH),
        "caminho_faiss": str(DEFAULT_FAISS_PATH),
        "caminho_mapping": str(DEFAULT_MAPPING_PATH),
        "caminho_entidades": str(DEFAULT_ENTITY_JSON),
        "prompts_utilizados": {
            "extracao": PROMPT_EXTRACAO_COM_DESCRICAO,
            "filtragem": None # Pulamos a filtragem!
        }
    }

# ==========================================
# 2. CARREGAMENTO
# ==========================================
def carregar_recursos():
    config = describe_myself()
    recursos = utils.carregar_recursos_padrao(config)
    
    print("📥 [Pipeline] Carregando índice BM25 (Lucene)...")
    recursos["searcher_bm25"] = carregar_indice_bm25(config["caminho_lucene"])
    
    return recursos

# ==========================================
# 3. LÓGICA ESTRATÉGICA E FUSÃO TARDIA
# ==========================================
def executar_pipeline(pergunta, recursos):
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    searcher_bm25 = recursos["searcher_bm25"]
    config = describe_myself()

    # --- ETAPA 1: EXTRAÇÃO ---
    with medir_tempo("Etapa 1: Extração (LLM)"):
        prompt_extracao = config["prompts_utilizados"]["extracao"].format(pergunta=pergunta)
        resposta_bruta_1 = utils.chamar_llm(prompt_extracao, config["modelo_llm"])

        entidades_json = utils.extrair_json_seguro(resposta_bruta_1).get('entities', [])
        entidades_json = utils.normalizar_entidades_extraidas(entidades_json)


    # --- ETAPA 2: RECUPERAÇÃO HÍBRIDA ---
    # Experimente alterar a string de busca aqui! 
    # Atualmente usa "nome: descrição" para se alinhar ao seu índice.
    textos_busca_faiss = []
    textos_busca_bm25 = []
    
    for ent in entidades_json:
        nome = ent.get('name', '')
        desc = ent.get('description', '')
        
        # FAISS costuma ir melhor com frases contínuas
        textos_busca_faiss.append(f"{nome}. {desc}")
        
        # BM25 vai receber o formato exato em que foi indexado
        textos_busca_bm25.append(f"{nome}: {desc}")

    with medir_tempo("Etapa 2A: Busca FAISS"):
        # FAISS normalmente retorna lista de listas (uma pra cada entidade extraída)
        cand_faiss_listas = utils.buscar_faiss(
            textos_busca_faiss,
            index_entidades,
            lista_uris_entidades,
            encoder,
            top_k=config["top_k_faiss"],
        )
        # Achata a lista do FAISS (priorizando as primeiras posições de cada entidade)
        cand_faiss = list(dict.fromkeys([u for sub in zip_longest(*cand_faiss_listas) for u in sub if u]))

    with medir_tempo("Etapa 2B: Busca BM25"):
        cand_bm25 = []
        for txt in textos_busca_bm25:
            # Busca no BM25 para cada entidade
            res_bm25 = buscar_bm25(txt, searcher_bm25, top_k=config["top_k_bm25"])
            cand_bm25.append(res_bm25)
        # Achata a lista do BM25
        cand_bm25_flat = list(dict.fromkeys([u for sub in zip_longest(*cand_bm25) for u in sub if u]))

    with medir_tempo("Etapa 2C: Fusão Tardia (Intercalada)"):
        # INTERCALA 1 a 1: FAISS, BM25, FAISS, BM25...
        intercalados = [val for pair in zip_longest(cand_faiss, cand_bm25_flat) for val in pair if val is not None]
        
        # Remove as duplicatas mantendo a ordem do rank
        cand_entidades = list(dict.fromkeys(intercalados))
        
        # Opcional: Garante que não ultrapasse 50 candidatos globais, se desejar.
        cand_entidades = cand_entidades[:50]

    # --- ETAPA 3: PULA A FILTRAGEM ---
    # Como é só primeira etapa, não chamamos a LLM de novo.

    # --- LOG ---
    with medir_tempo("Etapa 4: Log em Disco"):
        log_item = {
            "pergunta": pergunta,
            "etapa_1_extracao": {
                "prompt_enviado": prompt_extracao, 
                "resposta_bruta_llm": resposta_bruta_1, 
                "entidades_geradas": entidades_json
            },
            "etapa_2_hibrida": {
                "lista_candidatos_faiss_e_bm25": cand_entidades,
                "dicionario_contexto_corte": {} # Pode deixar vazio para poupar disco
            },
            "etapa_3_filtragem": None # ESSENCIAL PARA O RAIO-X FUNCIONAR
        }
        
        arquivo_log_seguro = recursos.get("arquivo_log_atual", "log_hibrido_fallback.jsonl")
        utils.salvar_log_qualitativo(arquivo_log_seguro, log_item)

    return cand_entidades