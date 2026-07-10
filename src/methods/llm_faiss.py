import json
from src.llm.prompts import PROMPT_EXTRACAO_TEMPLATE, PROMPT_FILTRAGEM_TEMPLATE
from src.pipeline import utils


# ==========================================
# 1. IDENTIDADE DO PIPELINE
# ==========================================
def describe_myself():
    return {
        "nome_pipeline": "Extrator Ancorado com Descrição (FAISS Misto)",
        "detalhes_metodologia": (
            "Neste experimento, o LLM extrai as entidades e inventa uma descrição hipotética. "
            "A busca no FAISS concatena o nome e a descrição gerada. "
            "Na filtragem, o LLM é forçado a usar as entidades extraídas na etapa 1 como 'âncora'."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 8,
        "usar_cache_de": None,
        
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
    return utils.carregar_recursos_padrao(config)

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

    # --- ETAPA 1.5: ESTRATÉGIA FAISS ---
    textos_busca_faiss = []
    for ent in entidades_json:
        nome = ent.get("name", "")
        descricao = ent.get("description", "")
        texto_bge = f"Represent this sentence for searching relevant passages: {nome}. {descricao}"
        textos_busca_faiss.append(texto_bge)

    # --- ETAPA 2: RECUPERAÇÃO ---
    cand_entidades = utils.buscar_faiss(textos_busca_faiss, index_entidades, lista_uris_entidades, encoder, top_k=config["top_k_faiss"])
    dicionario_corte = {uri: dict_textos.get(uri, "No description available.") for uri in cand_entidades}
    texto_candidatos = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)

    # --- ETAPA 3: FILTRO ---
    # Preenche o template de filtro passando as variáveis formatadas
    prompt_filtragem = PROMPT_FILTRAGEM_TEMPLATE.format(
        pergunta=pergunta,
        conceitos=json.dumps(entidades_json, indent=2, ensure_ascii=False),
        candidatos=texto_candidatos
    )
    
    resposta_bruta_2 = utils.chamar_llm(prompt_filtragem, config["modelo_llm"])
    uris_finais = utils.extrair_uris_curta(resposta_bruta_2, dicionario_corte)

    # --- LOG ---
    log_item = {
        "pergunta": pergunta,
        "etapa_1_extracao": {"prompt_enviado": prompt_extracao, "resposta_bruta_llm": resposta_bruta_1, "entidades_geradas": entidades_json},
        "etapa_2_faiss": {"lista_candidatos_recuperados": cand_entidades, "dicionario_contexto_corte": dicionario_corte},
        "etapa_3_filtragem": {"prompt_enviado": prompt_filtragem, "resposta_bruta_llm": resposta_bruta_2, "uris_finais": uris_finais}
    }
    
    arquivo_log_seguro = recursos.get("arquivo_log_atual", "log_standalone_fallback.jsonl")
    utils.salvar_log_qualitativo(arquivo_log_seguro, log_item)

    return uris_finais
