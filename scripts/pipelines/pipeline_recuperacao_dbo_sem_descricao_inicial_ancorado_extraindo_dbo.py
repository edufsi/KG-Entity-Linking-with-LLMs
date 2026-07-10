import json
import faiss
import re
import requests
from sentence_transformers import SentenceTransformer
from hdt import HDTDocument

import difflib

OLLAMA_URL = "http://localhost:11434/api/generate"
MODELO_LLM = "gemma3:12b"


FEZ_PRINT_DO_PROMPT1 = False
FEZ_PRINT_DO_PROMPT2 = False

def carregar_dict_textos_entidades():
    """Carrega o dicionário de textos pré-limpos para as entidades."""
    with open("data/entities/entidades_e_classes_para_biencoder.json", 'r', encoding='utf-8') as f:
        dict_textos = json.load(f)
    return dict_textos

# ==========================================
# 1. FUNÇÃO DE CARREGAMENTO
# ==========================================
def carregar_recursos():
    """Carrega os modelos pesados e os índices do disco para a RAM."""
    print("📥 [Pipeline] Carregando recursos pesados na RAM...")
    
    encoder = SentenceTransformer('BAAI/bge-base-en-v1.5', device='cuda')

    print("📥 [Pipeline] Carregando FAISS de Entidades...")
    index_entidades = faiss.read_index("dbpedia_bge_index.faiss", faiss.IO_FLAG_MMAP)
    with open("dbpedia_bge_mapping.json", 'r', encoding='utf-8') as f:
        lista_uris_entidades = json.load(f)

    print("✅ [Pipeline] Todos os recursos carregados com sucesso!")
    
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "dict_textos_entidades": carregar_dict_textos_entidades()
    }

# ==========================================
# 2. FUNÇÕES AUXILIARES E LLM
# ==========================================
def chamar_llama(prompt):
    payload = {
        "model": MODELO_LLM,
        "prompt": prompt,
        "stream": False,
        "temperature": 0.0 # Determinístico
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()['response'].strip()
    except Exception as e:
        print(f"❌ Erro no Ollama: {e}")
        return ""

def extrair_json_seguro(texto_resposta):
    """
    Extrai e padroniza JSONs de respostas de LLMs, garantindo o formato interno:
    {"entities": [{"name": "...", "description": "..."}]}
    """
    texto_limpo = texto_resposta.strip()
    match_md = re.search(r'```json\s*(\{.*?\}|\[.*?\])\s*```', texto_resposta, re.DOTALL)
                         
    if match_md:
        texto_limpo = match_md.group(1)

    match_dict = re.search(r'\{.*\}', texto_limpo, re.DOTALL)
    match_array = re.search(r'\[.*\]', texto_limpo, re.DOTALL)
    
    resultado_bruto = None
    try:
        if match_dict:
            resultado_bruto = json.loads(match_dict.group(0))
        elif match_array:
            resultado_bruto = json.loads(match_array.group(0))
        else:
            resultado_bruto = json.loads(texto_limpo)
    except json.JSONDecodeError:
        print(f"⚠️ [Aviso] Falha ao decodificar JSON. Texto original:\n{texto_resposta}")
        return {"entities": []}

    resultado_final = {"entities": []}
    lista_entidades = []

    if isinstance(resultado_bruto, list):
        lista_entidades = resultado_bruto
    elif isinstance(resultado_bruto, dict):
        lista_entidades = resultado_bruto.get('entities', [])
        if not lista_entidades and "name" in resultado_bruto:
            lista_entidades = [resultado_bruto]

    if isinstance(lista_entidades, list):
        for item in lista_entidades:
            if isinstance(item, dict):
                nome = item.get("name", item.get("id", item.get("value", "")))
                descricao = item.get("description", item.get("desc", ""))
                if nome:
                    resultado_final["entities"].append({
                        "name": str(nome).strip(),
                        "description": str(descricao).strip()
                    })
            elif isinstance(item, str) and item.strip():
                # Transforma a string simples em um dicionário padronizado
                resultado_final["entities"].append({
                    "name": item.strip(),
                    "description": ""
                })

    return resultado_final

import numpy as np

def buscar_faiss(textos, index, lista_uris, encoder, top_k=15, prefixo_filtro=None):
    """Realiza a busca vetorial usando o encoder repassado."""
    uris_candidatas = []
    if not textos: 
        return uris_candidatas
    
    vetores_busca = encoder.encode(textos, convert_to_numpy=True, normalize_embeddings=True)
    vetores_busca = vetores_busca.astype(np.float32)
    distancias, indices = index.search(vetores_busca, top_k)
    
    for i in range(len(textos)):
        for j in range(top_k):
            idx = indices[i][j]
            
            if idx == -1:
                continue
                
            uri = lista_uris[idx]
            
            if prefixo_filtro and not uri.startswith(prefixo_filtro):
                continue
                
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
                
    return uris_candidatas

# ==========================================
# 3. FUNÇÃO DE EXECUÇÃO PRINCIPAL
# ==========================================
import os

def executar_pipeline(pergunta, recursos):
    global FEZ_PRINT_DO_PROMPT1, FEZ_PRINT_DO_PROMPT2
    encoder, index_entidades, lista_uris_entidades, dict_textos_entidades = recursos["encoder"], recursos["index_entidades"], recursos["lista_uris_entidades"], recursos["dict_textos_entidades"]

    # ==========================================
    # --- ETAPA 1: EXTRAÇÃO LÉXICA (ENTIDADES + ONTOLOGIA) ---
    # ==========================================
    prompt_extracao = f"""You are an expert in Named Entity Recognition and Knowledge Graph Ontology. Your ONLY job is to extract the key proper nouns AND categorical concepts from the question.

CRITICAL RULES:
1. Extract exact names of specific entities (people, places, organizations).
2. Extract key ontological concepts/categories (e.g., "movie", "river", "mayor", "country").
3. DO NOT extract verbs, actions, or relational words.
4. You MUST format the output as a valid JSON object matching exactly this schema:
{{
"entities": ["Entity 1", "Concept 2"]
}}

Example:
Question: Which river flows near the Eiffel Tower in Paris?
Output:
{{
"entities": ["river", "Eiffel Tower", "Paris"]
}}

Question: {pergunta}"""

    resposta_bruta_1 = chamar_llama(prompt_extracao)
    # A função segura vai extrair a lista de dicionários [{"name": "...", "description": ""}]
    entidades_json = extrair_json_seguro(resposta_bruta_1).get('entities', [])

    # ==========================================
    # --- ETAPA 1.5: FAISS (FOCO LÉXICO TOTAL) ---
    # ==========================================
    textos_busca_faiss = []
    nomes_ancora = [] 
    
    for ent in entidades_json:
        nome = ent.get("name", "")
        if nome:
            nomes_ancora.append(nome)
            # Busca baseada apenas na string do nome para garantir o alto recall no FAISS
            texto_bge = f"Represent this sentence for searching relevant passages: {nome}"
            textos_busca_faiss.append(texto_bge)

    # ==========================================
    # --- ETAPA 2 e 2.5: CORTE E CONTEXTO ---
    # ==========================================
    cand_entidades = buscar_faiss(textos_busca_faiss, index_entidades, lista_uris_entidades, encoder, top_k=16)
    dicionario_corte = {uri: dict_textos_entidades.get(uri, "No description available.") for uri in cand_entidades}
    texto_candidatos_com_contexto = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)
    
    # Prepara a âncora limpa (apenas os nomes/conceitos)
    ancora_json = json.dumps(nomes_ancora, ensure_ascii=False)

    # ==========================================
    # --- ETAPA 3: FILTRO ANCORADO COM REGRA ONTOLÓGICA ---
    # ==========================================
    prompt_filtragem = f"""You are an expert in Knowledge Graph Disambiguation. Given a question, the specific concepts extracted from it, and a dictionary of candidate DBpedia URIs, select ONLY the URIs that correctly represent the extracted concepts.

CRITICAL RULES:
1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
2. STRICT CONCEPT MATCHING: Map the candidates ONLY to the "Extracted Concepts" provided.
3. THE ONTOLOGY RULE (DBR vs DBO): 
   - Use 'dbr:' (DBpedia Resource) for specific proper nouns (e.g., a specific person, a specific city).
   - Use 'dbo:' (DBpedia Ontology) for general categories or concepts (e.g., river, movie, person, city). If a concept is a general category, PREFER the 'dbo:' class over a 'dbr:' article about the concept.
4. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

Example:
Question: Which river flows near the Eiffel Tower in Paris?
Extracted Concepts (Your anchor):
["river", "Eiffel Tower", "Paris"]
Candidates: 
{{
"dbr:Eiffel_Tower": "The Eiffel Tower is a wrought-iron lattice tower in Paris.",
"dbr:Paris": "Paris is the capital of France.",
"dbo:River": "A river is a natural flowing watercourse.",
"dbr:River": "A river is a natural flowing watercourse (Wikipedia Article).",
"dbr:River_Seine": "The Seine is a river in northern France."
}}
Output:
["dbo:River", "dbr:Eiffel_Tower", "dbr:Paris"]

Now do it for the following:
Question: {pergunta}

Extracted Concepts (Your anchor): 
{ancora_json}

Candidates Retrieved: 
{texto_candidatos_com_contexto}

Output:"""

    resposta_bruta_2 = chamar_llama(prompt_filtragem)
    padrao_uri = r'((?:dbr|dbo|dbp):[a-zA-Z0-9_\-\(\)\.\,\'\+]+)'
    uris_finais = [u.strip("',\"") for u in re.findall(padrao_uri, resposta_bruta_2) if u.strip("',\"") in dicionario_corte]

    # ==========================================
    # ETAPA FINAL: ESCRITA DO LOG ESTRUTURADO (.jsonl)
    # ==========================================
    nome_script = os.path.basename(__file__).replace('.py', '')
    arquivo_log = f"log_qualitativo_{nome_script}.jsonl"
    
    log_item = {
        "pergunta": pergunta,
        "etapa_1_extracao": {
            "prompt_enviado": prompt_extracao,
            "resposta_bruta_llm": resposta_bruta_1,
            "entidades_geradas": entidades_json
        },
        "etapa_2_faiss": {
            "lista_candidatos_recuperados": cand_entidades,
            "dicionario_contexto_corte": dicionario_corte
        },
        "etapa_3_filtragem": {
            "prompt_enviado": prompt_filtragem,
            "resposta_bruta_llm": resposta_bruta_2,
            "uris_finais": uris_finais
        }
    }
    
    try:
        with open(arquivo_log, "a", encoding="utf-8") as f_log:
            f_log.write(json.dumps(log_item, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"⚠️ Aviso: Não foi possível escrever no log qualitativo JSON. Erro: {e}")

    return uris_finais


# ==========================================
# MODO STANDALONE (Para testes rápidos sem o avaliador)
# ==========================================
if __name__ == "__main__":
    recs = carregar_recursos()

    print("EXECUTANDO EXEMPLO") 
    p1 = "Which architect of Marine Corps Air Station Kaneohe Bay was also tenant of New Sanno hotel?"
    res1 = executar_pipeline(p1, recs)
    print(f"\nPergunta: {p1}\nResultado: {res1}\n")
    print("-" * 50)

    print("Mode interativo: Digite 'sair' para encerrar.")

    while True:
        pergunta = input("\n📝 Pergunta: ")
        if pergunta.lower() in ['sair', 'exit', 'quit']:
            break
            
        resposta = executar_pipeline(pergunta, recs)
        print(f"Resultado: {resposta}")