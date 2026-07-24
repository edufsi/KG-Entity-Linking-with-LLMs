import json

from src.pipeline import utils


PROMPT_EXTRACAO_COM_DESCRICAO = """You are an expert in Named Entity Recognition and Knowledge Graph Concept Extraction.
Your job is to extract the key nodes from the question AND generate a brief, hypothetical Wikipedia-style description for each entity based strictly on the clues in the question.

CRITICAL RULES:
1. EXTRACTION: Extract explicitly mentioned Proper Nouns AND key Ontology Types (e.g., "movies", "monarchs", "country"). Ignore irrelevant common nouns.
2. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
3. Format the output EXACTLY as a JSON object with "name" and "description" for each entity.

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
1. EXTRACTION: Extract every mentioned Proper Nouns AND key Ontology Types (e.g., "movies", "monarchs", "country"). Ignore irrelevant common nouns.
2. NO PREMATURE ANSWERING: DO NOT answer the question. Your ONLY job is to extract the explicit concepts present in the text. Never infer or add external concepts as answers.
3. OUTPUT: Return ONLY a flat JSON list of strings. No descriptions. No explanations.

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
Given a question, the specific concepts extracted from it (with their contextual descriptions), and a dictionary of candidate DBpedia URIs, select ONLY the URIs that correctly represent the extracted concepts.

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
Given a question, the specific concepts extracted from it, and a JSON dictionary of candidate DBpedia URIs (with their descriptions), select ONLY the URIs that correctly match the exact concepts in the question.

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


def extrair_entidades(pergunta, recursos, config, prompt_template):
    cache = recursos.get("cache_extracoes", {})
    if pergunta in cache:
        etapa_cache = cache[pergunta]
        return (
            etapa_cache.get("prompt_enviado", ""),
            etapa_cache.get("resposta_bruta_llm", ""),
            etapa_cache.get("entidades_geradas", []),
        )

    prompt = prompt_template.format(pergunta=pergunta)
    resposta = utils.chamar_llm(prompt, config["modelo_llm"])
    entidades = utils.extrair_json_seguro(resposta).get("entities", [])
    return prompt, resposta, entidades


def entidade_nome(entidade):
    if isinstance(entidade, dict):
        return str(entidade.get("name", "")).strip()
    return str(entidade).strip()


def entidade_descricao(entidade):
    if isinstance(entidade, dict):
        return str(entidade.get("description", "")).strip()
    return ""


def montar_texto_nome(entidade):
    nome = entidade_nome(entidade)
    return f"Represent this sentence for searching relevant passages: {nome}" if nome else ""


def montar_texto_nome_descricao(entidade):
    nome = entidade_nome(entidade)
    descricao = entidade_descricao(entidade)
    texto = f"{nome}. {descricao}".strip()
    return f"Represent this sentence for searching relevant passages: {texto}" if texto else ""


def buscar_por_textos(textos, recursos, top_k):
    textos = [texto for texto in textos if texto]
    return utils.buscar_faiss(
        textos,
        recursos["index_entidades"],
        recursos["lista_uris_entidades"],
        recursos["encoder"],
        top_k=top_k,
    )


def executar_com_faiss(pergunta, recursos, config, prompt_extracao, prompt_filtragem, montar_candidatos):
    prompt_enviado, resposta_bruta_1, entidades = extrair_entidades(
        pergunta,
        recursos,
        config,
        prompt_extracao,
    )

    cand_entidades = montar_candidatos(entidades, recursos, config)
    dict_textos = recursos["dict_textos_entidades"]
    dicionario_corte = {
        uri: dict_textos.get(uri, "No description available.")
        for uri in cand_entidades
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
