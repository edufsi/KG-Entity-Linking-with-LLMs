import json
from src.methods.dbo_variants import PROMPT_EXTRACAO_COM_DESCRICAO, PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO
from src.pipeline import utils
from src.retrieval.bm25_utils import buscar_bm25, carregar_indice_bm25
from config import DEFAULT_LUCENE_INDEX_PATH, DEFAULT_FAISS_PATH, DEFAULT_MAPPING_PATH, DEFAULT_ENTITY_JSON

import time
from contextlib import contextmanager

PROMPT_EXTRACAO_TEMPLATE = PROMPT_EXTRACAO_COM_DESCRICAO
PROMPT_FILTRAGEM_TEMPLATE = PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO


# Definindo o timer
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
        "nome_pipeline": "Extrator Ancorado com Descrição (FAISS + BM25)",
        "detalhes_metodologia": (
            "Neste experimento, o LLM extrai as entidades e inventa uma descrição hipotética. "
            "A busca no FAISS concatena o nome e a descrição gerada. "
            "Na filtragem, o LLM é forçado a usar as entidades extraídas na etapa 1 como 'âncora'."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 10,
        "top_k_bm25": 10,
        "usar_cache_de": None,
        "caminho_lucene": str(DEFAULT_LUCENE_INDEX_PATH),
        "caminho_faiss": str(DEFAULT_FAISS_PATH),
        "caminho_mapping": str(DEFAULT_MAPPING_PATH),
        "caminho_entidades": str(DEFAULT_ENTITY_JSON),
        # Guardando os prompts originais para posteridade no relatório!
        "prompts_utilizados": {
            "extracao": PROMPT_EXTRACAO_TEMPLATE,
            "filtragem": PROMPT_FILTRAGEM_TEMPLATE
        }
    }

# ==========================================
# 2. CARREGAMENTO
# ==========================================
def carregar_recursos():
    config = describe_myself()
    recursos = utils.carregar_recursos_padrao(config)
    recursos["searcher_bm25"] = carregar_indice_bm25(config["caminho_lucene"])
    
    return recursos

# ==========================================
# 3. LÓGICA ESTRATÉGICA
# ==========================================
def executar_pipeline(pergunta, recursos):
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    dict_textos = recursos["dict_textos_entidades"]
    cache = recursos["cache_extracoes"]
    config = describe_myself()

    # --- ETAPA 1: EXTRAÇÃO ---
    with medir_tempo("Etapa 1: Extração (LLM/Cache)"):
        if pergunta in cache:
            prompt_extracao = cache[pergunta].get("prompt_enviado", "")
            resposta_bruta_1 = cache[pergunta].get("resposta_bruta_llm", "")
            entidades_json = cache[pergunta].get("entidades_geradas", [])
        else:
            # Preenche o template global com a pergunta atual
            prompt_extracao = PROMPT_EXTRACAO_TEMPLATE.format(pergunta=pergunta)
            resposta_bruta_1 = utils.chamar_llm(prompt_extracao, config["modelo_llm"])

            entidades_json = utils.extrair_json_seguro(resposta_bruta_1).get('entities', [])
        
        entidades_json = utils.normalizar_entidades_extraidas(entidades_json)


    # --- ETAPA 2: RECUPERAÇÃO ---
    textos_busca = [f"{ent.get('name')} {ent.get('description')}" for ent in entidades_json]
    
    with medir_tempo("Etapa 2A: Busca FAISS"):
        cand_faiss = utils.buscar_faiss(
            textos_busca,
            index_entidades,
            lista_uris_entidades,
            encoder,
            top_k=config["top_k_faiss"],
        )
    
    with medir_tempo("Etapa 2B: Busca BM25"):
        cand_bm25 = buscar_bm25(pergunta, recursos["searcher_bm25"], top_k=config["top_k_bm25"])
    
    with medir_tempo("Etapa 2C: Construção do Dicionário"):
        cand_entidades = list(dict.fromkeys(cand_faiss + cand_bm25))
        dicionario_corte = {uri: dict_textos.get(uri, "No description available.") for uri in cand_entidades}
        texto_candidatos = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)


    # --- ETAPA 3: FILTRO ---
    with medir_tempo("Etapa 3: Filtragem (LLM)"):
        # Preenche o template de filtro passando as variáveis formatadas
        prompt_filtragem = PROMPT_FILTRAGEM_TEMPLATE.format(
            pergunta=pergunta,
            conceitos=json.dumps(entidades_json, indent=2, ensure_ascii=False),
            candidatos=texto_candidatos
        )
        
        resposta_bruta_2 = utils.chamar_llm(prompt_filtragem, config["modelo_llm"])
        uris_finais = utils.extrair_uris_curta(resposta_bruta_2, dicionario_corte)


    # --- LOG ---
    with medir_tempo("Etapa 4: Log em Disco"):
        log_item = {
            "pergunta": pergunta,
            "etapa_1_extracao": {"prompt_enviado": prompt_extracao, "resposta_bruta_llm": resposta_bruta_1, "entidades_geradas": entidades_json},
            "etapa_2_hibrida": {
                "lista_candidatos_faiss_e_bm25": cand_entidades,
                "dicionario_contexto_corte": dicionario_corte,
            },
            "etapa_3_filtragem": {"prompt_enviado": prompt_filtragem, "resposta_bruta_llm": resposta_bruta_2, "uris_finais": uris_finais}
        }
        
        arquivo_log_seguro = recursos.get("arquivo_log_atual", "log_standalone_fallback.jsonl")
        utils.salvar_log_qualitativo(arquivo_log_seguro, log_item)

    return uris_finais
