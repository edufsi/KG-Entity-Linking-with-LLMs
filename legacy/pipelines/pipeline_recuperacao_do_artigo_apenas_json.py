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
        "format": "json",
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
    """Extrator robusto para lidar com o texto livre do artigo e JSONs."""
    import re
    
    # 1. TENTA EXTRAIR JSON (Se por milagre ele formatar)
    match_dict = re.search(r'\{.*?\}', texto_resposta, re.DOTALL)
    match_array = re.search(r'\[.*?\]', texto_resposta, re.DOTALL)
    
    try:
        if match_dict and "entities" in match_dict.group(0):
            return json.loads(match_dict.group(0))
        elif match_array:
            return json.loads(match_array.group(0))
    except json.JSONDecodeError:
        pass
        
    # 2. FALLBACK DA ETAPA 3 (Caçador de URIs brutas)
    # Pega imediatamente tudo que for dbr:, dbo: ou dbp:
    uris_encontradas = re.findall(r'(dbr:[a-zA-Z0-9_\-\(\)\.]+|dbo:[a-zA-Z0-9_\-\.]+|dbp:[a-zA-Z0-9_\-\.]+)', texto_resposta)
    if uris_encontradas:
        return list(set(uris_encontradas)) # Retorna sem duplicatas

    # 3. FALLBACK DA ETAPA 1 (O Parser de Texto Livre do Gemma)
    # Se chegou aqui, é o texto com "**Entities:**", listas com vírgulas, etc.
    termos_extraidos = []
    linhas = texto_resposta.split('\n')
    
    for linha in linhas:
        # Limpeza de markdown
        linha = linha.replace('**', '').strip()
        
        # Ignora cabeçalhos ou frases tagarelas longas
        if not linha or linha.endswith(':') or 'Here is' in linha or 'breakdown' in linha.lower():
            continue
            
        # Remove marcadores de lista (*, -, +, 1.)
        linha = re.sub(r'^[\*\-\+]\s*|^\d+\.\s*', '', linha)
        
        # Estratégia A: Função com parênteses ex: "tenant_of (architect, New Sanno)"
        if '(' in linha and ')' in linha:
            relacao = linha.split('(')[0].strip()
            if relacao: termos_extraidos.append(relacao)
            dentro = linha[linha.find('(')+1:linha.find(')')]
            termos_extraidos.extend([t.strip() for t in dentro.split(',')])
            
        # Estratégia B: Entidade Tipada ex: "New Sanno hotel: Hotel"
        elif ':' in linha:
            partes = linha.split(':')
            termos_extraidos.extend([p.strip() for p in partes])
            
        # Estratégia C: Lista com vírgulas ex: "Marine Corps, architect, tenant"
        elif ',' in linha:
            termos_extraidos.extend([t.strip() for t in linha.split(',')])
            
        # Estratégia D: Linhas curtas (apenas um termo ou frase pequena)
        elif len(linha.split()) <= 8:
            termos_extraidos.append(linha)
            
    # Limpa os termos: remove espaços extras e ignora palavras com menos de 2 letras
    termos_limpos = list(set([t.strip() for t in termos_extraidos if len(t.strip()) > 2]))
    
    if termos_limpos:
        return termos_limpos

    print(f"⚠️ [Aviso] Falha total no Parser. O modelo gerou lixo irrecuperável.")
    return []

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

    # ETAPA 1: Extração com o prompt EXATO do artigo
    prompt_extracao = f"""Your task is to help to link Information from Questions to Knowledge Graphs. Please generate a list with all entities, relations and types for the following Question. Please generate one list with all entities. You MUST format the output as a valid JSON object matching exactly this schema:
    {{
    "entities": ["list of entities"],
    "relations": ["list of relations"]
    }}

    Question: {pergunta}"""
    
    if not FEZ_PRINT_DO_PROMPT1:
        print(f"\n📢 [DEBUG] Prompt de Extração:\n{prompt_extracao}\n")
        FEZ_PRINT_DO_PROMPT1 = True
    
    resposta_bruta_1 = chamar_llama(prompt_extracao)

    print(f"🔍 Resposta bruta da extração: {resposta_bruta_1}")

    conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
    
    # --- NOVA LÓGICA DE PARSER PARA O PROMPT DO ARTIGO ---
    # Como o prompt pede uma lista única, o LLM pode retornar uma list ou dict.
    if isinstance(conceitos_extraidos, dict):
        lista_termos = conceitos_extraidos.get('entities', []) + conceitos_extraidos.get('relations', [])
    elif isinstance(conceitos_extraidos, list):
        lista_termos = conceitos_extraidos
    else:
        lista_termos = []
        
    print(f"🔍 Termos unificados para busca: {lista_termos}")

    # ETAPA 2: Busca Densa Direcionada (Mesma lista para os dois bancos)
    # top_k=15 em cada banco para simular os 30 candidatos do artigo!
    cand_entidades = buscar_faiss(lista_termos, index_entidades, lista_uris_entidades, encoder, top_k=15)
    print(f"🔍 Candidatos de entidades: {cand_entidades}")

    # Busca relações com o filtro "dbo:" e "dbp:"
    cand_relacoes = buscar_faiss(lista_termos, index_relacoes, lista_uris_relacoes, encoder, top_k=15, prefixo_filtro=("dbo:", "dbp:"))
    print(f"🔍 Candidatos de relações: {cand_relacoes}")

    candidatos_brutos = cand_entidades + cand_relacoes

    # ETAPA 3: Filtragem com LLM (Prompt exato do artigo)
    lista_candidatos_ent = json.dumps(cand_entidades)
    lista_candidatos_rel = json.dumps(cand_relacoes)

    prompt_filtragem = f"""Your task is to help to link Information from Questions to Knowledge Graphs. From the following list of entities: {lista_candidatos_ent}. And the following list of relations: {lista_candidatos_rel}. Which of them are required to write a SPARQL query to answer the question: {pergunta} Please return as less entities and relations as possible. Please return ONLY a flat JSON array of strings containing the IDs. Do not include any explanations.

    Example Output:
    ["dbr:Entity_1", "dbo:relation_1"]"""

    if not FEZ_PRINT_DO_PROMPT2:
        print(f"\n📢 [DEBUG] Prompt de Filtragem:\n{prompt_filtragem}\n")
        FEZ_PRINT_DO_PROMPT2 = True

    resposta_bruta_2 = chamar_llama(prompt_filtragem)


    import re
    # Captura a URI inteira, incluindo caracteres especiais como apóstrofos e parênteses
    padrao_uri = r'(dbr:[a-zA-Z0-9_\-\(\)\.\,\'\+]+|dbo:[a-zA-Z0-9_\-\.\,\'\+]+|dbp:[a-zA-Z0-9_\-\.\,\'\+]+)'
    
    uris_brutas = re.findall(padrao_uri, resposta_bruta_2)
    
    uris_finais = []
    for uri in uris_brutas:
        # Limpa pontuação agarrada no final (ex: dbr:Teste, -> dbr:Teste)
        uri_limpa = uri.strip("',\"")
        if uri_limpa not in uris_finais:
            uris_finais.append(uri_limpa)
    
    print(f"🔍 Resposta bruta da filtragem: {resposta_bruta_2}")
    print(f"🔍 URIs finais limpas: {uris_finais}")


        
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