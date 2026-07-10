import json
import faiss
import re
import requests
from sentence_transformers import SentenceTransformer

# ==========================================
# 1. CARREGAMENTO DOS MODELOS E BANCOS
# ==========================================
print("Carregando recursos...")
encoder = SentenceTransformer('all-MiniLM-L6-v2')

# Carrega FAISS de ENTIDADES
print("Carregando FAISS de Entidades...")
index_entidades = faiss.read_index("dbpedia_entities.faiss")
with open("lista_uris_ordenada.json", 'r', encoding='utf-8') as f:
    lista_uris_entidades = json.load(f)

# Carrega FAISS de RELAÇÕES (Certifique-se de ter gerado esses arquivos)
print("Carregando FAISS de Relações...")
index_relacoes = faiss.read_index("dbpedia_relations.faiss")
with open("lista_uris_relacoes.json", 'r', encoding='utf-8') as f:
    # Transforma as chaves ("dbo:spouse") em uma lista ordenada
    lista_uris_relacoes = list(json.load(f).keys())

OLLAMA_URL = "http://localhost:11434/api/generate"
MODELO_LLM = "llama3.1"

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
        print(f"Erro no Ollama: {e}")
        return ""

def extrair_json_seguro(texto_resposta):
    """Extrai JSON da resposta mesmo que o modelo adicione texto indesejado ao redor."""
    try:
        # Tenta achar o primeiro { ou [ e o último } ou ]
        inicio = texto_resposta.find('{')
        fim = texto_resposta.rfind('}') + 1
        if inicio == -1 or fim == 0:
            # Tenta arrays
            inicio = texto_resposta.find('[')
            fim = texto_resposta.rfind(']') + 1
            
        json_str = texto_resposta[inicio:fim]
        return json.loads(json_str)
    except Exception as e:
        print(f"Falha ao decodificar JSON. Resposta bruta:\n{texto_resposta}")
        return None

def buscar_faiss(textos, index, lista_uris, top_k=5, prefixo_filtro=None):
    """Realiza a busca vetorial genérica (serve para entidades e relações)."""
    uris_candidatas = []
    if not textos: return uris_candidatas
    
    vetores_busca = encoder.encode(textos, convert_to_numpy=True)
    faiss.normalize_L2(vetores_busca)
    
    distancias, indices = index.search(vetores_busca, top_k)
    
    for i in range(len(textos)):
        for j in range(top_k):
            uri = lista_uris[indices[i][j]]
        
                
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
                
    return uris_candidatas

# ==========================================
# 3. O PIPELINE PRINCIPAL CORRIGIDO
# ==========================================

def pipeline_recuperacao(pergunta):
    print(f"\n{'='*60}\nPERGUNTA: '{pergunta}'\n{'='*60}")

    # ETAPA 1: Extração Separada (Entidades vs Relações)
    prompt_extracao = f"""You are an expert in Knowledge Graphs. Extract named entities and relation concepts from the question.
Return ONLY a valid JSON object matching this exact schema, without any other text or markdown:
{{"entities": ["entity1", "entity2"], "relations": ["relation1"]}}

Question: {pergunta}"""
    
    print("1. LLaMA extraindo conceitos base...")
    resposta_bruta_1 = chamar_llama(prompt_extracao)
    conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
    
    # Prevenção de falhas
    if not conceitos_extraidos:
        conceitos_extraidos = {"entities": [], "relations": []}
        
    print(f"   -> Extraído: {conceitos_extraidos}")

    # ETAPA 2: Busca Densa Direcionada
    print("\n2. FAISS buscando top candidatos nos dois bancos...")
    
    # Busca entidades no banco de entidades
    cand_entidades = buscar_faiss(conceitos_extraidos.get('entities', []), index_entidades, lista_uris_entidades, top_k=5)
    
    # Busca relações no banco de relações (opcional: forçar apenas ontologia limpa com prefixo 'dbo:')
    cand_relacoes = buscar_faiss(conceitos_extraidos.get('relations', []), index_relacoes, lista_uris_relacoes, top_k=5, prefixo_filtro="http://dbpedia.org/ontology/")
    
    candidatos_brutos = cand_entidades + cand_relacoes
    
    print(f"   -> {len(candidatos_brutos)} URIs brutas recuperadas (Cenário A).")
    for c in candidatos_brutos: print(f"      * {c}")

    # ETAPA 3: Filtragem com LLM (Agora com FEW-SHOT)
    print("\n3. LLaMA filtrando os candidatos finais (Few-Shot)...")
    
    # Transformando a lista em JSON string para o prompt
    lista_candidatos_json = json.dumps(candidatos_brutos)
    
    prompt_filtragem = f"""You are an AI that filters Knowledge Graph URIs for SPARQL generation. 
Given a question and a list of candidate URIs, return ONLY a JSON array containing the URIs strictly necessary to answer the question.

Example:
Question: Who is the wife of Barack Obama?
Candidates: ["dbr:Barack_Obama", "dbr:The_Wife", "dbo:spouse", "dbo:president"]
Output: ["dbr:Barack_Obama", "dbo:spouse"]

Now do it for the following:
Question: {pergunta}
Candidates: {lista_candidatos_json}
Output:"""

    resposta_bruta_2 = chamar_llama(prompt_filtragem)
    uris_finais = extrair_json_seguro(resposta_bruta_2)
    
    # Fallback caso o modelo ainda falhe
    if uris_finais is None:
        uris_finais = []
    
    print(f"   -> URIs finais filtradas (Cenário B): {len(uris_finais)}")
    for uri in uris_finais:
        print(f"      * {uri}")
        
    return candidatos_brutos, uris_finais

# ==========================================
# TESTE DO SISTEMA
# ==========================================
if __name__ == "__main__":
    pipeline_recuperacao("Which architect of Marine Corps Air Station Kaneohe Bay was also tenant of New Sanno hotel?")
    pipeline_recuperacao("In how many nations can I find dishes made of Shallot?")