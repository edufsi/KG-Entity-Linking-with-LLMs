import json
import faiss
import re
import requests
from sentence_transformers import SentenceTransformer

OLLAMA_URL = "http://localhost:11434/api/generate"
MODELO_LLM = "gemma3:12b"


FEZ_PRINT_DO_PROMPT1 = False
FEZ_PRINT_DO_PROMPT2 = False


# ==========================================
# 1. FUNÇÃO DE CARREGAMENTO (Executada 1x pelo Avaliador)
# ==========================================
def carregar_recursos():
    """Carrega os modelos pesados e os índices do disco para a RAM."""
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
    
    # Retorna um dicionário com tudo que o pipeline precisa para rodar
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
    """Extrator agressivo que também corrige dicionários aninhados acidentais."""
    import re
    match_dict = re.search(r'\{.*?\}', texto_resposta, re.DOTALL)
    match_array = re.search(r'\[.*?\]', texto_resposta, re.DOTALL)
    
    resultado = None
    try:
        if match_dict and "entities" in match_dict.group(0):
            resultado = json.loads(match_dict.group(0))
        elif match_array:
            resultado = json.loads(match_array.group(0))
    except json.JSONDecodeError:
        print(f"⚠️ [Aviso] Regex falhou ao decodificar JSON. Texto: {texto_resposta}")
        return None

    # --- BLINDAGEM CONTRA DICIONÁRIOS ANINHADOS ---
    # Se o LLM retornar [{"type": "person", "name": "Sam"}] em vez de ["Sam"]
    if isinstance(resultado, dict):
        for chave in ['entities', 'relations']:
            if chave in resultado and isinstance(resultado[chave], list):
                lista_plana = []
                for item in resultado[chave]:
                    if isinstance(item, dict):
                        # Pega o valor da chave 'name', 'value' ou 'id'
                        valor = item.get('name', item.get('value', item.get('id', '')))
                        if valor: lista_plana.append(valor)
                    elif isinstance(item, str):
                        lista_plana.append(item)
                resultado[chave] = lista_plana
                
    return resultado

def buscar_faiss(textos, index, lista_uris, encoder, top_k=5, prefixo_filtro=None):
    """Realiza a busca vetorial usando o encoder repassado."""
    uris_candidatas = []
    if not textos: return uris_candidatas
    
    vetores_busca = encoder.encode(textos, convert_to_numpy=True)
    faiss.normalize_L2(vetores_busca)
    
    distancias, indices = index.search(vetores_busca, top_k)
    
    for i in range(len(textos)):
        for j in range(top_k):
            uri = lista_uris[indices[i][j]]
            
            # Lógica de filtro restaurada e corrigida
            if prefixo_filtro and not uri.startswith(prefixo_filtro):
                continue
                
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
                
    return uris_candidatas

# ==========================================
# 3. FUNÇÃO DE EXECUÇÃO PRINCIPAL
# ==========================================
def executar_pipeline(pergunta, recursos):
    """
    Recebe uma string (pergunta) e o dicionário de recursos.
    Retorna uma lista de strings (URIs finais).
    """

    global FEZ_PRINT_DO_PROMPT1, FEZ_PRINT_DO_PROMPT2

    # Desempacota os recursos para não ter que chamar globais
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    index_relacoes = recursos["index_relacoes"]
    lista_uris_relacoes = recursos["lista_uris_relacoes"]

    # ETAPA 1: Extração Separada com Expansão de Sinônimos
    prompt_extracao = f"""You are a strict Syntax Analyzer. Your ONLY job is to identify Proper Nouns and Verbs in a sentence and format them into a flat JSON object.

    CRITICAL RULES:
    1. "entities" MUST be a list of simple strings. DO NOT use nested objects or "type" keys.
    2. "relations" MUST be a list of strings (the verb + 2 synonyms).

    Example Input: Which architect of Marine Corps Air Station Kaneohe Bay was also tenant of New Sanno hotel?
    Example Output:
    {{"entities": ["Marine Corps Air Station Kaneohe Bay", "New Sanno hotel"], "relations": ["architect", "designer", "tenant", "renter"]}}

    Real Input: {pergunta}
    Output:"""
    
    if not FEZ_PRINT_DO_PROMPT1:
        print(f"\n📢 [DEBUG] Prompt de Extração:\n{prompt_extracao}\n")
        FEZ_PRINT_DO_PROMPT1 = True
    
    resposta_bruta_1 = chamar_llama(prompt_extracao)

    print(f"🔍 Resposta bruta da extração: {resposta_bruta_1}")

    conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
    
    if not conceitos_extraidos:
        conceitos_extraidos = {"entities": [], "relations": []}
    
    print(f"🔍 Conceitos extraídos: {conceitos_extraidos}")

    # ETAPA 2: Busca Densa Direcionada
    cand_entidades = buscar_faiss(conceitos_extraidos.get('entities', []), index_entidades, lista_uris_entidades, encoder, top_k=5)

    print(f"🔍 Candidatos de entidades: {cand_entidades}")

    # Busca relações com o filtro corrigido para "dbo:" e "dbp:"
    cand_relacoes = buscar_faiss(conceitos_extraidos.get('relations', []), index_relacoes, lista_uris_relacoes, encoder, top_k=5, prefixo_filtro=("dbo:"))

    print(f"🔍 Candidatos de relações: {cand_relacoes}")

    candidatos_brutos = cand_entidades + cand_relacoes

    # ETAPA 3: Filtragem com LLM (Few-Shot Neutro)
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
    uris_finais = extrair_json_seguro(resposta_bruta_2)
    
    print(f"🔍 Resposta bruta da filtragem: {resposta_bruta_2}")
    print(f"🔍 URIs finais: {uris_finais}")

    if uris_finais is None:
        uris_finais = []
        
    # --- ESCOLHA DO CENÁRIO PARA AVALIAÇÃO ---
    # Para testar o Cenário B (Augmented & Filtered), retorne uris_finais
    # Para testar o Cenário A (Apenas Augmented, sem o passo 3), troque para: return candidatos_brutos
    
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