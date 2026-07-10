import json
import faiss
import re
import requests
from sentence_transformers import SentenceTransformer
from canonizar_entidades import obter_contextos_e_canonicizar
from hdt import HDTDocument

import difflib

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

    print("📥 [Pipeline] Carregando documento HDT...")
    hdt_document = HDTDocument("dbpedia2016-10/dbpedia2016-10.hdt")

    print("✅ [Pipeline] Todos os recursos carregados com sucesso!")
    
    # Retorna um dicionário com tudo que o pipeline precisa para rodar
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "documento_hdt": hdt_document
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



def aplicar_guardrail_lexical(uri_predita, candidatos_validos):
    """
    Verifica se a URI prevista pelo LLM existe na lista de candidatos válidos.
    Se não existir (alucinação), busca a string mais parecida (correção de typos).
    """
    # 1. Busca O(1) super rápida: Se o modelo acertou, devolvemos direto!
    if uri_predita in candidatos_validos:
        return uri_predita
    
    # 2. Guarda-corpos ativado: O modelo alucinou. Vamos tentar salvar.
    # cutoff=0.5 exige que as strings sejam pelo menos 50% semelhantes
    matches = difflib.get_close_matches(uri_predita, candidatos_validos, n=1, cutoff=0.5)
    
    if matches:
        uri_salva = matches[0]
        print(f"🛡️ [Guardrail] Alucinação corrigida: {uri_predita} ➡️ {uri_salva}")
        return uri_salva
    else:
        # Se a alucinação for um delírio total (sem nenhuma semelhança)
        print(f"⚠️ [Guardrail] URI alucinada e descartada: {uri_predita}")
        return None
    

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

    # ETAPA 1: Extração Separada com Expansão de Sinônimos
    prompt_extracao = f"""You are an expert in Named Entity Recognition for Knowledge Graphs. Your ONLY job is to extract the named entities (Proper Nouns, specific places, people, organizations, concepts) from the question.

    CRITICAL RULES:
    1. Extract the exact names as they appear in the text. Keep compound names together.
    2. DO NOT extract verbs, actions, or relational words.
    3. You MUST format the output as a valid JSON object matching exactly this schema:
    {{
    "entities": ["Entity 1", "Entity 2"]
    }}

    Example:
    Question: Who played the character Neo in the science fiction movie The Matrix?
    Output:
    {{
    "entities": ["Neo", "The Matrix"]
    }}

    Question: {pergunta}"""
    
    if not FEZ_PRINT_DO_PROMPT1:
        print(f"\n📢 [DEBUG] Prompt de Extração:\n{prompt_extracao}\n")
        FEZ_PRINT_DO_PROMPT1 = True

    resposta_bruta_1 = chamar_llama(prompt_extracao)
    conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
    
    textos_entidades = conceitos_extraidos.get('entities', [])
    print(f"🔍 Entidades para busca: {textos_entidades}")

    # ==========================================
    # ETAPA 2: BUSCA APENAS DE ENTIDADES (Top 25)
    # ==========================================
    # Passamos um Top-K maior porque agora o prompt tem espaço de sobra!
    cand_entidades = buscar_faiss(textos_entidades, index_entidades, lista_uris_entidades, encoder, top_k=25)
    print(f"🔍 Candidatos de entidades ({len(cand_entidades)}): {cand_entidades}")


    print(f"🔍 Candidatos brutos do FAISS: {len(cand_entidades)}")

    # ==========================================
    # ETAPA 3: LIMPEZA, CONTEXTO E CORTE
    # ==========================================
    # Passamos os 100 pelo HDT para fundir redirecionamentos e pegar os resumos
    dicionario_candidatos_completo = obter_contextos_e_canonicizar(cand_entidades, recursos["documento_hdt"], max_chars=250)
    
    dicionario_corte = dict(list(dicionario_candidatos_completo.items()))
    
    print(f"✨ Candidatos ÚNICOS enviados ao LLM: {len(dicionario_corte)}")

    # Converte para string formatada
    texto_candidatos_com_contexto = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)

    lista_candidatos_json = json.dumps(list(dicionario_corte.keys()))

    # ==========================================
    # ETAPA 3: FILTRAGEM DE ENTIDADES
    # ==========================================
        
    prompt_filtragem = f"""You are an expert in Knowledge Graph Disambiguation. 
    Given a question and a list of candidate DBpedia entity URIs, select ONLY the URIs that correctly represent the exact entities mentioned in the question.

    CRITICAL RULES:
    1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
    2. Choose the most specific and accurate URI for the context (e.g., if the question is about a movie, choose the URI ending in _(film)).
    3. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

    Example:
    Question: Where is the Eiffel Tower located in Paris?
    Candidates: ["dbr:Eiffel_Tower", "dbr:Paris", "dbr:Paris_Hilton", "dbr:Eiffel_Tower_(film)"]
    Output:
    ["dbr:Eiffel_Tower", "dbr:Paris"]

    Now do it for the following:
    Question: {pergunta}
    Candidates: {lista_candidatos_json}
    Output:"""

    if not FEZ_PRINT_DO_PROMPT2:
        print(f"\n📢 [DEBUG] Prompt de Filtragem:\n{prompt_filtragem}\n")
        FEZ_PRINT_DO_PROMPT2 = True

    resposta_bruta_2 = chamar_llama(prompt_filtragem)
    # Blindagem de Regex apenas para entidades (dbr:)
    padrao_uri = r'(dbr:[a-zA-Z0-9_\-\(\)\.\,\'\+]+)'
    uris_brutas = re.findall(padrao_uri, resposta_bruta_2)
    
    uris_finais = []
    for uri in uris_brutas:
        uri_limpa = uri.strip("',\"")
        if uri_limpa not in uris_finais:
            uris_finais.append(uri_limpa)
            

    # === A MÁGICA DO GUARDRAIL ENTRA AQUI ===
    
    # A nossa "Verdade Absoluta" são as chaves do dicionário que enviamos para o LLM
    candidatos_validos_set = set(dicionario_corte.keys())
    
    uris_finais = []
    for uri in uris_brutas:
        uri_limpa = uri.strip("',\"")
        
        # Passa pela verificação
        uri_corrigida = aplicar_guardrail_lexical(uri_limpa, candidatos_validos_set)
        
        # Só adiciona se o guardrail validou/corrigiu e se já não estiver na lista
        if uri_corrigida and uri_corrigida not in uris_finais:
            uris_finais.append(uri_corrigida)
            
    print(f"🔍 URIs finais limpas e validadas: {uris_finais}")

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