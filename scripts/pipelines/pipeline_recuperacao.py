import json
import faiss
import re
import requests
from sentence_transformers import SentenceTransformer

OLLAMA_URL = "http://localhost:11434/api/generate"
MODELO_LLM = "gemma3:12b"  # Mantive o seu modelo!

FEZ_PRINT_DO_PROMPT1 = False
FEZ_PRINT_DO_PROMPT2 = False

# ==========================================
# 1. FUNÇÃO DE CARREGAMENTO (Executada 1x)
# ==========================================
def carregar_recursos():
    print("📥 [Pipeline] Carregando recursos pesados na RAM...")
    encoder = SentenceTransformer('all-MiniLM-L6-v2')

    print("📥 [Pipeline] Carregando FAISS de Entidades...")
    index_entidades = faiss.read_index("dbpedia_entities.faiss")
    with open("lista_uris_ordenada.json", 'r', encoding='utf-8') as f:
        lista_uris_entidades = json.load(f)

    print("📥 [Pipeline] Carregando FAISS de Relações...")
    index_relacoes = faiss.read_index("dbpedia_relations.faiss")
    with open("lista_uris_relacoes.json", 'r', encoding='utf-8') as f:
        lista_uris_relacoes = list(json.load(f).keys())

    print("✅ [Pipeline] Todos os recursos carregados com sucesso!")
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "index_relacoes": index_relacoes,
        "lista_uris_relacoes": lista_uris_relacoes
    }

# ==========================================
# 2. FUNÇÕES AUXILIARES E LLM
# ==========================================
def chamar_llama(prompt):
    payload = {
        "model": MODELO_LLM,
        "prompt": prompt,
        "stream": False,
        "temperature": 0.0,
        "format": "json" # MANTEMOS A CAMISA DE FORÇAS JSON
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()['response'].strip()
    except Exception as e:
        print(f"❌ Erro no Ollama: {e}")
        return ""

def extrair_json_seguro(texto_resposta):
    """Lê o JSON formatado devolvido pela LLM."""
    match_dict = re.search(r'\{.*?\}', texto_resposta, re.DOTALL)
    try:
        if match_dict and "entities" in match_dict.group(0):
            return json.loads(match_dict.group(0))
        return json.loads(texto_resposta)
    except json.JSONDecodeError:
        return {"entities": [], "relations": []}

def buscar_faiss(textos, index, lista_uris, encoder, top_k=15, prefixo_filtro=None):
    uris_candidatas = []
    if not textos: return uris_candidatas
    
    vetores_busca = encoder.encode(textos, convert_to_numpy=True)
    faiss.normalize_L2(vetores_busca)
    
    distancias, indices = index.search(vetores_busca, top_k)
    
    for i in range(len(textos)):
        for j in range(top_k):
            uri = lista_uris[indices[i][j]]
            
            # Suporta Tuplas de Prefixos (dbo: e dbp:)
            if prefixo_filtro:
                prefixos = (prefixo_filtro,) if isinstance(prefixo_filtro, str) else prefixo_filtro
                if not uri.startswith(prefixos):
                    continue
                    
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
                
    return uris_candidatas

# ==========================================
# 3. FUNÇÃO DE EXECUÇÃO PRINCIPAL
# ==========================================
def executar_pipeline(pergunta, recursos):
    global FEZ_PRINT_DO_PROMPT1, FEZ_PRINT_DO_PROMPT2
    
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    index_relacoes = recursos["index_relacoes"]
    lista_uris_relacoes = recursos["lista_uris_relacoes"]

    # ----------------------------------------------------
    # ETAPA 1: O PROMPT CAMPEÃO (Separado + Sinónimos)
    # ----------------------------------------------------
    prompt_extracao = f"""You are an expert in Knowledge Graphs. Your ONLY job is to identify Named Entities and Relation actions in a sentence.

CRITICAL RULES:
1. "entities" MUST be a list of simple strings. Keep compound proper nouns together.
2. "relations" MUST be a list of strings. Provide the relation + 2 standard database-like synonyms (e.g., 'written by' -> 'author', 'writer').
3. You MUST format the output as a valid JSON object matching exactly this schema. Do not add nested objects:
{{
  "entities": ["entity_1", "entity_2"],
  "relations": ["relation", "synonym_1", "synonym_2"]
}}

Input: {pergunta}"""
    
    if not FEZ_PRINT_DO_PROMPT1:
        print(f"\n📢 [DEBUG] Prompt de Extração:\n{prompt_extracao}\n")
        FEZ_PRINT_DO_PROMPT1 = True
    
    resposta_bruta_1 = chamar_llama(prompt_extracao)
    print(f"🔍 Resposta bruta da extração: {resposta_bruta_1}")

    conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
    
    textos_entidades = conceitos_extraidos.get('entities', [])
    textos_relacoes = conceitos_extraidos.get('relations', [])
    print(f"🔍 Entidades para busca: {textos_entidades}")
    print(f"🔍 Relações para busca: {textos_relacoes}")

    # ----------------------------------------------------
    # ETAPA 2: BUSCA SEPARADA COM TOP 30 (15 + 15)
    # ----------------------------------------------------
    cand_entidades = buscar_faiss(textos_entidades, index_entidades, lista_uris_entidades, encoder, top_k=15)
    print(f"🔍 Candidatos de entidades: {len(cand_entidades)} itens")

    cand_relacoes = buscar_faiss(textos_relacoes, index_relacoes, lista_uris_relacoes, encoder, top_k=15, prefixo_filtro=("dbo:", "dbp:"))
    print(f"🔍 Candidatos de relações: {len(cand_relacoes)} itens")

    candidatos_brutos = cand_entidades + cand_relacoes

    # ----------------------------------------------------
    # ETAPA 3: FILTRAGEM (Sem inventar URIs)
    # ----------------------------------------------------
    lista_candidatos_json = json.dumps(candidatos_brutos)
    
    prompt_filtragem = f"""You filter Knowledge Graph URIs for SPARQL generation. 
Given a question and a list of candidate URIs, return ONLY a JSON array containing the URIs strictly necessary to answer the question.
CRITICAL RULE: You MUST select ONLY from the provided Candidates list. Do not invent or hallucinate URIs.

Example:
Question: Where is the Eiffel Tower located?
Candidates: ["dbr:Eiffel_Tower", "dbr:Paris", "dbo:location", "dbo:architect"]
Output: ["dbr:Eiffel_Tower", "dbo:location"]

Now do it for the following:
Question: {pergunta}
Candidates: {lista_candidatos_json}
Output:"""

    if not FEZ_PRINT_DO_PROMPT2:
        print(f"\n📢 [DEBUG] Prompt de Filtragem:\n{prompt_filtragem}\n")
        FEZ_PRINT_DO_PROMPT2 = True

    resposta_bruta_2 = chamar_llama(prompt_filtragem)
    
    # ----------------------------------------------------
    # BLINDAGEM MÁXIMA DA ETAPA 3 (Regex à Prova de Bala)
    # ----------------------------------------------------
    padrao_uri = r'(dbr:[a-zA-Z0-9_\-\(\)\.\,\'\+]+|dbo:[a-zA-Z0-9_\-\.\,\'\+]+|dbp:[a-zA-Z0-9_\-\.\,\'\+]+)'
    uris_brutas = re.findall(padrao_uri, resposta_bruta_2)
    
    uris_finais = []
    for uri in uris_brutas:
        uri_limpa = uri.strip("',\"")
        if uri_limpa not in uris_finais:
            uris_finais.append(uri_limpa)
    
    print(f"🔍 URIs finais limpas: {uris_finais}")

    return uris_finais