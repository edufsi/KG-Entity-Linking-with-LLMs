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

        # ==========================================
    # NOVO: CARREGAMENTO DO CACHE JSONL
    # ==========================================
    # SUBSTITUA PELO NOME DO SEU ARQUIVO DE LOG ORIGINAL DA 1ª EXECUÇÃO
    caminho_cache = "log_qualitativo_pipeline_recuperacao_dbo_sem_descricao_inicial_ancorado.jsonl" 
    cache_extracoes = {}
    
    if os.path.exists(caminho_cache):
        print(f"📥 [Pipeline] Carregando cache de extração de: {caminho_cache}")
        with open(caminho_cache, 'r', encoding='utf-8') as f:
            for linha in f:
                if linha.strip():
                    item = json.loads(linha)
                    pergunta_cache = item.get("pergunta")
                    if pergunta_cache:
                        # Guarda apenas a Etapa 1 atrelada à pergunta
                        cache_extracoes[pergunta_cache] = item
        print(f"✅ [Pipeline] {len(cache_extracoes)} extrações em cache carregadas!")
    else:
        print(f"⚠️ [Pipeline] Cache {caminho_cache} não encontrado. Executará LLM 1 do zero.")


    print("✅ [Pipeline] Todos os recursos carregados com sucesso!")
    
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "dict_textos_entidades": carregar_dict_textos_entidades(),
        "cache_extracoes": cache_extracoes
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
    
    # Unpack dos recursos básicos
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    dict_textos_entidades = recursos["dict_textos_entidades"]
    cache_extracoes = recursos.get("cache_extracoes", {})

    # Inicializa variáveis para evitar erro de escopo no Log
    prompt_extracao = ""
    resposta_bruta_1 = ""
    entidades_json = []
    nomes_ancora = []
    cand_entidades = []

# ==========================================
    # FLUXO COM CACHE (Recuperação Instantânea)
    # ==========================================
    if pergunta in cache_extracoes:
        linha_cache = cache_extracoes[pergunta]
        
        # 1. Resgata a Etapa 1
        etapa_1 = linha_cache.get("etapa_1_extracao", {})
        prompt_extracao = etapa_1.get("prompt_enviado", "")
        resposta_bruta_1 = etapa_1.get("resposta_bruta_llm", "")
        
        # A entidade extraída é a lista de conceitos/classes
        entidades_json = etapa_1.get("entidades_geradas", [])
        nomes_ancora = entidades_json  
        
        # 2. Resgata a Etapa 2 e RECORTA NO TOP 8 POR ENTIDADE
        etapa_2 = linha_cache.get("etapa_2_faiss", {})
        cand_entidades_cache = etapa_2.get("lista_candidatos_recuperados", [])
        
        cand_entidades = []
        k_cache = 16
        k_novo = 8
        
        # Itera pulando de 16 em 16, e pega apenas do índice atual (i) até (i + 8)
        for i in range(0, len(cand_entidades_cache), k_cache):
            cand_entidades.extend(cand_entidades_cache[i : i + k_novo])

    # ==========================================
    # FLUXO SEM CACHE (Execução Completa)
    # ==========================================
    else:
        # --- ETAPA 1: EXTRAÇÃO VIA LLM ---
        prompt_extracao = f"""You are an expert in Named Entity Recognition for Knowledge Graphs. Your ONLY job is to extract the named entities (Proper Nouns, specific places, people, organizations, concepts) from the question.
CRITICAL RULES:
1. Extract the exact names as they appear in the text. Keep compound names together.
2. DO NOT extract verbs, actions, or relational words.
3. You MUST format the output as a valid JSON object matching exactly this schema:
{{
"entities": ["Entity 1", "Entity 2"]
}}
Question: {pergunta}"""

        resposta_bruta_1 = chamar_llama(prompt_extracao)
        
        # Extrai a lista de strings (nomes)
        entidades_json = extrair_json_seguro(resposta_bruta_1).get('entities', [])
        nomes_ancora = entidades_json

        # --- ETAPA 1.5: EMBEDDING + FAISS ---
        textos_busca_faiss = []
        for nome in nomes_ancora:
            if nome:  # Verifica se não é string vazia
                texto_bge = f"Represent this sentence for searching relevant passages: {nome}"
                textos_busca_faiss.append(texto_bge)

        # FAISS na GPU
        cand_entidades = buscar_faiss(textos_busca_faiss, index_entidades, lista_uris_entidades, encoder, top_k=8)

    # ==========================================
    # --- ETAPA 2: MONTAGEM DO CONTEXTO DE CORTES ---
    # ==========================================
    # Usa os 8 candidatos (seja do cache ou do FAISS)
    dicionario_corte = {uri: dict_textos_entidades.get(uri, "No description available.") for uri in cand_entidades}
    texto_candidatos_com_contexto = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)
    
    # Prepara a âncora em formato JSON (ex: '["Neo", "The Matrix"]')
    ancora_json = json.dumps(nomes_ancora, ensure_ascii=False)

    # ==========================================
    # --- ETAPA 3: FILTRO ANCORADO ---
    # ==========================================
    prompt_filtragem = f"""You are an expert in Knowledge Graph Disambiguation. Given a question, the specific concepts extracted from it, and a dictionary of candidate DBpedia URIs, select ONLY the URIs that correctly represent the extracted concepts.

CRITICAL RULES:
1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
2. STRICT CONCEPT MATCHING: Use the "Extracted Concepts" as your absolute guide. Map the candidates ONLY to these specific entities.
3. Choose the most specific and accurate URI for the context (e.g., if the question is about a movie, choose the URI ending in _(film)).
4. THE ESCAPE HATCH: If no candidate accurately matches an extracted concept, ignore it. Do not force a bad match.
5. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

Example:
Question: Where is the Eiffel Tower located in Paris?
Extracted Concepts (Your anchor):
["Eiffel Tower", "Paris"]
Candidates: 
{{
"dbr:Eiffel_Tower": "The Eiffel Tower is a wrought-iron lattice tower in Paris, France.",
"dbr:Paris": "Paris is the capital of France.",
"dbr:Paris_Hilton": "Paris Whitney Hilton is an American media personality.",
"dbr:Eiffel_Tower_(film)": "Eiffel Tower is a 1928 film."
}}
Output:
["dbr:Eiffel_Tower", "dbr:Paris"]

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