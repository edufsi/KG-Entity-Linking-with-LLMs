import json
import re

from src.pipeline import utils



PROMPT_EXTRACAO_COM_DESCRICAO_LIVRE = """
You are an expert in Named Entity Recognition and Knowledge Graph Concept Extraction.
Your job is to extract the key nodes from the question AND generate a brief, hypothetical Wikipedia-style description for each entity based strictly on the clues in the question.

CRITICAL RULES:
1. EXTRACTION: Extract explicitly mentioned Proper Nouns AND key Ontology Types (e.g., "movies", "monarchs", "country"). Ignore irrelevant common nouns.
2. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
3. OUTPUT FORMAT: Format the output EXACTLY as a JSON object containing an "entities" array. Each item must have a "name" and "description".

Example:
Question: When was the first Apple computer released by Steve Jobs?
Output:
{{
  "entities": [
    {{
      "name": "Apple",
      "description": "A brand or company associated with computers."
    }},
    {{
      "name": "computer",
      "description": "A type of machine or device."
    }},
    {{
      "name": "Steve Jobs",
      "description": "A person associated with releasing an Apple computer."
    }}
  ]
}}

Question: {pergunta}"""


PROMPT_EXTRACAO_COM_DESCRICAO = """You are an expert in Named Entity Recognition and Knowledge Graph Concept Extraction.
Extract all key entities, classes, and concepts from the question AND generate a brief, hypothetical Wikipedia-style description for each entity based strictly on the clues in the question.

CRITICAL RULES:
1. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
2. OUTPUT FORMAT: You MUST return a JSON object with a single key named "entities". The value must be a list of dictionaries, where each dictionary has exactly two keys: "name" and "description".

Expected JSON Format:
{{
  "entities": [
    {{
      "name": "extracted concept 1",
      "description": "brief Wikipedia-style description"
    }}
  ]
}}

Question: {pergunta}"""


PROMPT_EXTRACAO_COM_DESCRICAO1 = """You are an expert in Named Entity Recognition and Knowledge Graph Concept Extraction.
Extract all key entities, classes, and concepts from the question AND generate a brief, hypothetical Wikipedia-style description for each entity based strictly on the clues in the question.

CRITICAL RULES:
1. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
2. OUTPUT FORMAT: Format the output EXACTLY as a JSON object with a single key "entities" containing the list of extracted items with "name" and "description".

Example:
Question: When was the first Apple computer released by Steve Jobs?
Output:
{{
  "entities": [
    {{
      "name": "Apple",
      "description": "A brand or company associated with computers."
    }},
    {{
      "name": "computer",
      "description": "A type of machine or device."
    }},
    {{
      "name": "Steve Jobs",
      "description": "A person associated with releasing an Apple computer."
    }}
  ]
}}

Question: {pergunta}"""


PROMPT_EXTRACAO_SEM_DESCRICAO = """You are an expert in Named Entity Recognition and Knowledge Graph Concept Extraction.
Extract all key entities, classes, and concepts from the question.

CRITICAL RULES:
1. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
2. OUTPUT FORMAT: You MUST return a JSON object with a single key named "entities". The value must be a flat list of strings. Do not add descriptions or explanations.

Expected JSON Format:
{{
  "entities": [
    "concept 1",
    "concept 2"
  ]
}}

Question: {pergunta}"""


PROMPT_EXTRACAO_SEM_DESCRICAO1 = """You are an expert in Named Entity Recognition and Knowledge Graph Concept Extraction.
Extract all key entities, classes, and concepts from the question.

CRITICAL RULES:
1. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
2. OUTPUT FORMAT: Return ONLY a JSON object containing an "entities" array with a flat list of strings. No descriptions. No explanations.

Example:
Question: When was the first Apple computer released by Steve Jobs?
Output:
{{
  "entities": [
    "Apple",
    "computer",
    "Steve Jobs"
  ]
}}

Question: {pergunta}"""

PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO = """You are an expert in Knowledge Graph Disambiguation.
Given a question, the specific concepts extracted from it (with their contextual descriptions), and a dictionary of candidate URIs, select ONLY the URIs that correctly represent the extracted concepts.

CRITICAL RULES:
1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
2. DBR vs DBO: Select 'dbr:' URIs for specific entities (people, places) and 'dbo:' URIs for general concepts/classes (e.g., river, movies, mayor).
3. STRICT CONCEPT MATCHING: Use the "Extracted Concepts" and their descriptions as your absolute guide. Map the candidates ONLY to these specific concepts.
4. THE ESCAPE HATCH: If no candidate accurately matches an extracted concept, ignore it. Do not force a bad match.
5. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

Example:
Question: Are there any rivers near the Eiffel Tower in France?
Extracted Concepts (Your anchor):
[
  {{"name": "Eiffel Tower", "description": "A landmark located in France."}},
  {{"name": "France", "description": "A country."}},
  {{"name": "rivers", "description": "A type of flowing body of water."}}
]
Candidates:
{{
  "dbr:Eiffel_Tower": "The Eiffel Tower is a wrought-iron lattice tower in Paris, France.",
  "dbr:France": "France is a country whose capital is Paris.",
  "dbr:Paris": "Paris is the capital and most populous city of France.",
  "dbo:River": "A river is a natural flowing watercourse.",
  "dbr:River_Seine": "The Seine is a river in northern France."
}}
Output:
["dbr:Eiffel_Tower", "dbr:France", "dbo:River"]

Now do it for the following:
Question: {pergunta}

Extracted Concepts (Your anchor):
{conceitos}

Candidates Retrieved:
{candidatos}

Output:"""


PROMPT_FILTRAGEM_ANCORADA_SEM_DESCRICAO = """You are an expert in Knowledge Graph Disambiguation.
Given a question, the specific concepts extracted from it, and a JSON dictionary of candidate URIs (with their descriptions), select ONLY the URIs that correctly match the exact concepts in the question.

CRITICAL RULES:
1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
2. STRICT CONCEPT MATCHING: Use the "Extracted Concepts" as your absolute guide. Map the candidates ONLY to these specific entities.
3. DBR vs DBO: Select 'dbr:' URIs for specific entities (people, places) and 'dbo:' URIs for general concepts/classes (e.g., river, movies, mayor).
4. Read the descriptions carefully. If a candidate does not accurately match a concept explicitly mentioned in the question, DO NOT select it.
5. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

Example:
Question: Are there any rivers near the Eiffel Tower in France?
Extracted Concepts (Your anchor):
["Eiffel Tower", "France", "river"]
Candidates:
{{
  "dbr:Eiffel_Tower": "The Eiffel Tower is a wrought-iron lattice tower in Paris, France.",
  "dbr:France": "France is a country whose capital is Paris.",
  "dbr:Paris": "Paris is the capital and most populous city of France.",
  "dbo:River": "A river is a natural flowing watercourse.",
  "dbr:River": "A river is a natural flowing watercourse.",
  "dbr:River_Seine": "The Seine is a river in northern France."
}}
Output:
["dbr:Eiffel_Tower", "dbr:France", "dbo:River"]

Now do it for the following:
Question: {pergunta}
Extracted Concepts (Your anchor):
{conceitos}
Candidates Retrieved:
{candidatos}
Output:"""


def carregar_recursos_padrao(config):
    return utils.carregar_recursos_padrao(config)


def extrair_entidades(pergunta, config, prompt_template):
    # Sem lógica de cache aqui. Apenas a execução do zero.
    prompt = prompt_template.format(pergunta=pergunta)
    resposta = utils.chamar_llm(prompt, config["modelo_llm"])
    entidades = utils.extrair_json_seguro(resposta).get("entities", [])
    entidades = utils.normalizar_entidades_extraidas(entidades)
    return prompt, resposta, entidades


def entidade_nome(entidade):
    if isinstance(entidade, dict):
        return str(entidade.get("name", "")).strip()

    print(f"[WARN] Unexpected entity format: {entidade}. Expected a dict with 'name' key.")
    # Se for string, tenta cortar qualquer coisa a partir de "(Desc:"
    texto = str(entidade).strip()
    # Pega só a parte antes do (Desc:
    nome_puro = re.split(r'\s*\(\s*Desc\s*:', texto, flags=re.IGNORECASE)[0]
    return nome_puro.strip()


def entidade_descricao(entidade):
    if isinstance(entidade, dict):
        return str(entidade.get("description", "")).strip()
    
    # Se for string, tenta capturar o que está dentro de (Desc: ... )
    texto = str(entidade).strip()
    match = re.search(r'\(\s*Desc\s*:\s*(.*?)\s*\)', texto, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return ""


PREFIXO = "Represent this sentence for searching relevant passages: "

def montar_texto_nome(entidade, usar_prefixo=True):
    nome = entidade_nome(entidade)
    if not nome:
        return ""
    return f"{PREFIXO}{nome}" if usar_prefixo else nome

def montar_texto_nome_descricao(entidade, usar_prefixo=True):
    nome = entidade_nome(entidade)
    descricao = entidade_descricao(entidade)
    texto = f"{nome}. {descricao}".strip()
    if not texto:
        return ""
    return f"{PREFIXO}{texto}" if usar_prefixo else texto


def buscar_por_textos(textos, recursos, top_k):
    textos = [texto for texto in textos if texto]
    resultados_agrupados = []
    
    for texto in textos:
        # Busca isoladamente para cada entidade e anexa como uma sublista
        candidatos_da_entidade = utils.buscar_faiss(
            [texto],
            recursos["index_entidades"],
            recursos["lista_uris_entidades"],
            recursos["encoder"],
            top_k=top_k,
        )
        resultados_agrupados.append(candidatos_da_entidade)
        
    return resultados_agrupados


def executar_com_faiss(pergunta, recursos, config, prompt_extracao, prompt_filtragem, montar_candidatos):
    cache = recursos.get("cache_extracoes", {})
    usar_cache = bool(config.get("usar_cache_de"))

    # =========================================================================
    # ETAPAS 1 e 2: EXTRAÇÃO E RECUPERAÇÃO (Com Lógica de Cache)
    # =========================================================================
    if usar_cache and pergunta in cache:
        # --- CACHE HIT ---

        print("Pergunta encontrada na cache!")
        item_cache = cache[pergunta]
        etapa_1 = item_cache.get("etapa_1_extracao", {})
        prompt_enviado = etapa_1.get("prompt_enviado", "")
        resposta_bruta_1 = etapa_1.get("resposta_bruta_llm", "")
        entidades = etapa_1.get("entidades_geradas", [])

        # Puxa os candidatos salvos
        etapa_2 = item_cache.get("etapa_2_faiss", item_cache.get("etapa_2_bm25", item_cache.get("etapa_2_hibrida", {})))
        candidatos_salvos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
        
        k_antigo = config.get("k_antigo_cache", 50)
        k_atual = config.get("top_k_faiss", 50)

        # Se o usuário pediu um K maior agora, o FAISS precisa rodar de novo
        if k_atual > k_antigo:
            cand_entidades = montar_candidatos(entidades, recursos, config)
        else:
            cand_entidades = utils.redimensionar_candidatos_do_cache(candidatos_salvos, k_antigo, k_atual, len(entidades))

    else:
        # --- CACHE MISS (Roda do Zero) ---
        prompt_enviado, resposta_bruta_1, entidades = extrair_entidades(
            pergunta, config, prompt_extracao
        )
        cand_entidades = montar_candidatos(entidades, recursos, config)

    # =========================================================================
    # ETAPA 3: FILTRAGEM (Sempre Executa)
    # =========================================================================
    dict_textos = recursos["dict_textos_entidades"]
    
    # Achatamento (Flatten) seguro
    uris_flat = []
    for item in cand_entidades:
        if isinstance(item, list):
            uris_flat.extend(item)
        else:
            uris_flat.append(item)

    # Usa a lista achatada para montar os textos que vão para a LLM
    dicionario_corte = {
        uri: dict_textos.get(uri, "No description available.")
        for uri in uris_flat
    }
    
    texto_candidatos = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)
    texto_conceitos = json.dumps(entidades, indent=2, ensure_ascii=False)

    prompt_filtragem_enviado = prompt_filtragem.format(
        pergunta=pergunta,
        conceitos=texto_conceitos,
        candidatos=texto_candidatos,
    )
    resposta_bruta_2 = utils.chamar_llm(prompt_filtragem_enviado, config["modelo_llm"])
    uris_finais = utils.extrair_uris_curta(resposta_bruta_2, dicionario_corte)

    # =========================================================================
    # SALVAMENTO DO NOVO LOG
    # =========================================================================
    log_item = {
        "pergunta": pergunta,
        "etapa_1_extracao": {
            "prompt_enviado": prompt_enviado,
            "resposta_bruta_llm": resposta_bruta_1,
            "entidades_geradas": entidades,
        },
        "etapa_2_faiss": {
            "lista_candidatos_recuperados": cand_entidades, 
            "dicionario_contexto_corte": dicionario_corte,
        },
        "etapa_3_filtragem": {
            "prompt_enviado": prompt_filtragem_enviado,
            "resposta_bruta_llm": resposta_bruta_2,
            "uris_finais": uris_finais,
        },
    }

    arquivo_log = recursos.get("arquivo_log_atual", "log_standalone_fallback.jsonl")
    utils.salvar_log_qualitativo(arquivo_log, log_item)
    return uris_finais


def executar_com_faiss_apenas_primeira_etapa(pergunta, recursos, config, prompt_extracao, montar_candidatos):
    import json
    from src.pipeline import utils
    
    cache = recursos.get("cache_extracoes", {})
    usar_cache = bool(config.get("usar_cache_de"))

    # =========================================================================
    # ETAPAS 1 e 2: EXTRAÇÃO E RECUPERAÇÃO (Com Lógica de Cache)
    # =========================================================================
    if usar_cache and pergunta in cache:
        # --- CACHE HIT ---
        item_cache = cache[pergunta]
        etapa_1 = item_cache.get("etapa_1_extracao", {})
        prompt_enviado = etapa_1.get("prompt_enviado", "")
        resposta_bruta_1 = etapa_1.get("resposta_bruta_llm", "")
        entidades = etapa_1.get("entidades_geradas", [])

        # Puxa os candidatos salvos
        etapa_2 = item_cache.get("etapa_2_faiss", item_cache.get("etapa_2_bm25", item_cache.get("etapa_2_hibrida", {})))
        candidatos_salvos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
        
        k_antigo = config.get("k_antigo_cache", 50)
        k_atual = config.get("top_k_faiss", 50)

        # Se o usuário pediu um K maior agora, o FAISS precisa rodar de novo
        if k_atual > k_antigo:
            cand_entidades = montar_candidatos(entidades, recursos, config)
        else:
            cand_entidades = utils.redimensionar_candidatos_do_cache(candidatos_salvos, k_antigo, k_atual, len(entidades))

    else:
        # --- CACHE MISS (Roda do Zero) ---
        prompt_enviado, resposta_bruta_1, entidades = extrair_entidades(
            pergunta, config, prompt_extracao
        )
        cand_entidades = montar_candidatos(entidades, recursos, config)

    # =========================================================================
    # PREPARAÇÃO PARA O LOG (Achatamento e Dicionário)
    # =========================================================================
    dict_textos = recursos.get("dict_textos_entidades", {})
    uris_flat = []
    for item in cand_entidades:
        if isinstance(item, list):
            uris_flat.extend(item)
        else:
            uris_flat.append(item)

    dicionario_corte = {
        uri: dict_textos.get(uri, "No description available.")
        for uri in uris_flat
    }

    # =========================================================================
    # SALVAMENTO DO NOVO LOG (Sem Etapa 3)
    # =========================================================================
    log_item = {
        "pergunta": pergunta,
        "etapa_1_extracao": {
            "prompt_enviado": prompt_enviado,
            "resposta_bruta_llm": resposta_bruta_1,
            "entidades_geradas": entidades,
        },
        "etapa_2_faiss": {
            "lista_candidatos_recuperados": cand_entidades, 
            "dicionario_contexto_corte": dicionario_corte,
        },
        "etapa_3_filtragem": None, # Marcado como nulo pois foi pulado
    }

    arquivo_log = recursos.get("arquivo_log_atual", "log_standalone_recuperacao.jsonl")
    utils.salvar_log_qualitativo(arquivo_log, log_item)
    
    return cand_entidades