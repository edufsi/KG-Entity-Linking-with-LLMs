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
    with open("entidades_para_biencoder.json", 'r', encoding='utf-8') as f:
        dict_textos = json.load(f)
    return dict_textos

# ==========================================
# 1. FUNÇÃO DE CARREGAMENTO (Executada 1x pelo Avaliador)
# ==========================================
def carregar_recursos():
    """Carrega os modelos pesados e os índices do disco para a RAM."""
    print("📥 [Pipeline] Carregando recursos pesados na RAM...")
    
    encoder = SentenceTransformer('BAAI/bge-base-en-v1.5', device='cuda')

    print("📥 [Pipeline] Carregando FAISS de Entidades...")
    index_entidades = faiss.read_index("dbpedia_bge_index.faiss")
    with open("dbpedia_bge_mapping.json", 'r', encoding='utf-8') as f:
        lista_uris_entidades = json.load(f)

    print("📥 [Pipeline] Carregando documento HDT...")
    hdt_document = HDTDocument("dbpedia2016-10/dbpedia2016-10.hdt")

    print("✅ [Pipeline] Todos os recursos carregados com sucesso!")
    
    # Retorna um dicionário com tudo que o pipeline precisa para rodar
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "documento_hdt": hdt_document,
        "dict_textos_entidades": carregar_dict_textos_entidades() # Carrega o dicionário de textos pré-limpos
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
    Extrai e padroniza JSONs de respostas de LLMs, garantindo o formato:
    {"entities": [{"name": "...", "description": "..."}]}
    """
    # 1. Limpeza inicial: remove blocos de código markdown (```json ... ```)
    texto_limpo = texto_resposta.strip()
    match_md = re.search(r'```json\s*(\{.*?\}|\[.*?\])\s*```', texto_resposta, re.DOTALL)
                         
    if match_md:
        texto_limpo = match_md.group(1)

        # 2. Busca gulosa pelo objeto principal {} ou array []
        # Usamos {.*} em vez de {.*?} para garantir que pegamos o JSON inteiro, incluindo os aninhados
        match_dict = re.search(r'\{.*\}', texto_limpo, re.DOTALL)
        match_array = re.search(r'\[.*\]', texto_limpo, re.DOTALL)
    
        resultado_bruto = None
        try:
            if match_dict:
                resultado_bruto = json.loads(match_dict.group(0))
            elif match_array:
                resultado_bruto = json.loads(match_array.group(0))
            else:
                # Tenta decodificar o texto inteiro como último recurso
                resultado_bruto = json.loads(texto_limpo)
        except json.JSONDecodeError:
            print(f"⚠️ [Aviso] Falha ao decodificar JSON. Texto original:\n{texto_resposta}")
            return {"entities": []} # Retorno padrão seguro

        # --- BLINDAGEM E PADRONIZAÇÃO DE ESTRUTURA ---
        resultado_final = {"entities": []}
        lista_entidades = []

        # O LLM pode ter retornado apenas a lista: [{"name": "X", "description": "Y"}]
        if isinstance(resultado_bruto, list):
            lista_entidades = resultado_bruto
        # O LLM retornou um dicionário. Vamos buscar a chave 'entities'
        elif isinstance(resultado_bruto, dict):
            lista_entidades = resultado_bruto.get('entities', [])
            # Caso o LLM tenha retornado um único objeto entidade em vez da lista
            if not lista_entidades and "name" in resultado_bruto:
                lista_entidades = [resultado_bruto]

        # Força o formato {"name": "...", "description": "..."} para cada item
        if isinstance(lista_entidades, list):
            for item in lista_entidades:
                if isinstance(item, dict):
                    # Extrai os valores com fallbacks caso o LLM invente chaves
                    nome = item.get("name", item.get("id", item.get("value", "")))
                    descricao = item.get("description", item.get("desc", ""))
                    
                    if nome: # Só adiciona se tiver um nome
                        resultado_final["entities"].append({
                            "name": str(nome).strip(),
                            "description": str(descricao).strip()
                        })
                elif isinstance(item, str) and item.strip():
                    # Caso o LLM alucine e retorne uma lista de strings ["Google"]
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
    
    # 1. O normalize_embeddings=True já faz o L2 norm nativamente e com segurança
    vetores_busca = encoder.encode(textos, convert_to_numpy=True, normalize_embeddings=True)
    
    # 2. FAISS exige estritamente float32
    vetores_busca = vetores_busca.astype(np.float32)
    
    # 3. Busca no índice
    distancias, indices = index.search(vetores_busca, top_k)
    
    for i in range(len(textos)):
        for j in range(top_k):
            idx = indices[i][j]
            
            # BLINDAGEM CONTRA O BUG SILENCIOSO DO FAISS
            if idx == -1:
                continue
                
            uri = lista_uris[idx]
            
            # Lógica de filtro restaurada e corrigida
            if prefixo_filtro and not uri.startswith(prefixo_filtro):
                continue
                
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
                
    return uris_candidatas

# ==========================================
# 3. FUNÇÃO DE EXECUÇÃO PRINCIPAL
# ==========================================
import json
import re

def executar_pipeline(pergunta, recursos):
    """
    Recebe a pergunta e os recursos pré-carregados na memória.
    Retorna as URIs finais.
    """
    global FEZ_PRINT_DO_PROMPT1, FEZ_PRINT_DO_PROMPT2

    # Desempacota recursos
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    # NOVO: Um dicionário Python simples carregado a partir do 'entidades_para_biencoder.json'
    dict_textos_entidades = recursos["dict_textos_entidades"] 

    # ==========================================
    # ETAPA 1: EXTRAÇÃO GENERATIVA (HyDE)
    # ==========================================
    prompt_extracao = f"""You are an expert in Named Entity Recognition and Contextual Inference. 
    Your job is to extract the named entities from the question AND generate a brief, hypothetical Wikipedia-style description for each entity based strictly on the clues in the question.

    CRITICAL RULES:
    1. Extract exact names for Proper Nouns, specific places, people, or organizations.
    2. The "description" must explain what the entity is in the context of the question. Do not hallucinate external facts.
    3. Format the output EXACTLY as a JSON object matching this schema.

    Example:
    Question: Did the lead singer of Phoenix ever play a concert in Paris?
    Output:
    {{
    "entities": [
        {{
        "name": "Phoenix",
        "description": "A music band or musical group that performs concerts."
        }},
        {{
        "name": "Paris",
        "description": "A city, often a location for musical concerts."
        }}
    ]
    }}

    Question: {pergunta}"""
    
    if not FEZ_PRINT_DO_PROMPT1:
        print(f"\n📢 [DEBUG] Prompt de Extração:\n{prompt_extracao}\n")
        FEZ_PRINT_DO_PROMPT1 = True

    resposta_bruta_1 = chamar_llama(prompt_extracao)
    conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
    entidades_json = conceitos_extraidos.get('entities', [])
    
    print(f"🔍 Entidades geradas: {json.dumps(entidades_json, indent=2)}")

    # ==========================================
    # ETAPA 1.5: PREPARAÇÃO PARA O BI-ENCODER
    # ==========================================
    textos_busca_faiss = []
    
    for ent in entidades_json:
        nome = ent.get("name", "")
        desc = ent.get("description", "")
        # O prefixo MÁGICO do BGE
        texto_bge = f"Represent this sentence for searching relevant passages: {nome}: {desc}"
        textos_busca_faiss.append(texto_bge)

    # ==========================================
    # ETAPA 2: BUSCA HÍBRIDA NO FAISS
    # ==========================================
    # Como a matemática do BGE é muito boa, Top-15 já é mais do que suficiente!
    cand_entidades = buscar_faiss(textos_busca_faiss, index_entidades, lista_uris_entidades, encoder, top_k=15)
    print(f"🔍 Candidatos brutos do FAISS: {len(cand_entidades)}")

    # ==========================================
    # ETAPA 2.5: BUSCA DE CONTEXTO O(1) (Instantânea)
    # ==========================================
    # Em vez de HDT, apenas lemos o dicionário RAM!
    dicionario_corte = {}
    for uri in cand_entidades:
        if uri in dict_textos_entidades:
            # Pegamos o texto que já está limitadinho/limpo
            dicionario_corte[uri] = dict_textos_entidades[uri]
        else:
            dicionario_corte[uri] = "No description available."
            
    texto_candidatos_com_contexto = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)

    # ==========================================
    # ETAPA 3: FILTRAGEM DE ENTIDADES (O CROSS-ENCODER)
    # ==========================================
    prompt_filtragem = f"""You are an expert in Knowledge Graph Disambiguation. 
Given a question and a JSON dictionary containing candidate DBpedia entity URIs along with their short descriptions, select ONLY the URIs that correctly represent the exact entities mentioned in the question.

CRITICAL RULES:
1. You MUST select ONLY from the provided Candidates list (the keys of the JSON). Do not invent or hallucinate URIs.
2. Read the descriptions carefully to disambiguate. Choose the most specific and accurate URI for the context.
3. Return ONLY a flat JSON array of strings containing the selected URIs. Do not include descriptions in the output. No explanations.

Example:
Question: Where is the Eiffel Tower located in Paris?
Candidates: 
{{
  "dbr:Eiffel_Tower": "The Eiffel Tower is a wrought-iron lattice tower on the Champ de Mars in Paris, France.",
  "dbr:Paris": "Paris is the capital and most populous city of France.",
  "dbr:Paris_Hilton": "Paris Whitney Hilton is an American media personality, socialite, and model.",
  "dbr:Eiffel_Tower_(film)": "Eiffel Tower is a 2005 Swedish documentary film."
}}
Output:
["dbr:Eiffel_Tower", "dbr:Paris"]

Now do it for the following:
Question: {pergunta}
Candidates: 
{texto_candidatos_com_contexto}
Output:"""

    if not FEZ_PRINT_DO_PROMPT2:
        print(f"\n📢 [DEBUG] Prompt de Filtragem:\n{prompt_filtragem}\n")
        FEZ_PRINT_DO_PROMPT2 = True

    resposta_bruta_2 = chamar_llama(prompt_filtragem)
    
    padrao_uri = r'(dbr:[a-zA-Z0-9_\-\(\)\.\,\'\+]+)'
    uris_brutas = re.findall(padrao_uri, resposta_bruta_2)
    
    uris_finais = []
    for uri in uris_brutas:
        uri_limpa = uri.strip("',\"")
        if uri_limpa not in uris_finais and uri_limpa in dicionario_corte: # Segurança extra contra alucinação
            uris_finais.append(uri_limpa)
            
    print(f"🔍 URIs finais limpas: {uris_finais}")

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