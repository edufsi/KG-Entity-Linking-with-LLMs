import json
import faiss
import re
import requests
from sentence_transformers import SentenceTransformer
from hdt import HDTDocument
import os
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
# 1. FUNÇÃO DE CARREGAMENTO (Executada 1x pelo Avaliador)
# ==========================================
def carregar_recursos():
    """Carrega os modelos pesados, índices do disco e o CACHE de extração."""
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
    caminho_cache = "log_qualitativo_pipeline_recuperacao_dbo_descricao_ent_e_descricao_faiss.jsonl" 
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
                        cache_extracoes[pergunta_cache] = item.get("etapa_1_extracao", {})
        print(f"✅ [Pipeline] {len(cache_extracoes)} extrações em cache carregadas!")
    else:
        print(f"⚠️ [Pipeline] Cache {caminho_cache} não encontrado. Executará LLM 1 do zero.")

    print("✅ [Pipeline] Todos os recursos carregados com sucesso!")
    
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "dict_textos_entidades": carregar_dict_textos_entidades(),
        "cache_extracoes": cache_extracoes  # Passando o cache para a execução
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
    global FEZ_PRINT_DO_PROMPT1, FEZ_PRINT_DO_PROMPT2
    
    encoder = recursos["encoder"]
    index_entidades = recursos["index_entidades"]
    lista_uris_entidades = recursos["lista_uris_entidades"]
    dict_textos_entidades = recursos["dict_textos_entidades"]
    cache_extracoes = recursos["cache_extracoes"]

    # ==========================================
    # ETAPA 1: EXTRAÇÃO (VIA CACHE OU LLM)
    # ==========================================
    prompt_extracao = ""
    resposta_bruta_1 = ""
    entidades_json = []

    if pergunta in cache_extracoes:
        # MAGIA ACONTECENDO: Puxa direto da RAM!
        prompt_extracao = cache_extracoes[pergunta].get("prompt_enviado", "")
        resposta_bruta_1 = cache_extracoes[pergunta].get("resposta_bruta_llm", "")
        entidades_json = cache_extracoes[pergunta].get("entidades_geradas", [])
    else:
        # Fallback: Se por acaso a pergunta não estiver no log, ele gera na hora
        prompt_extracao = f"""You are an expert in Named Entity Recognition...""" # (Seu prompt longo aqui)
        resposta_bruta_1 = chamar_llama(prompt_extracao)
        conceitos_extraidos = extrair_json_seguro(resposta_bruta_1)
        
        # Blindagem
        if conceitos_extraidos is None or not isinstance(conceitos_extraidos, dict):
            conceitos_extraidos = {"entities": []}
            
        entidades_json = conceitos_extraidos.get('entities', [])

# --- ETAPA 1.5: FAISS DUPLO (ENSEMBLE RETRIEVAL) ---
    textos_busca_apenas_nome = []
    textos_busca_nome_e_desc = []
    
    for ent in entidades_json:
        nome = ent.get("name", "")
        descricao = ent.get("description", "")
        
        # Cria a string 1 (Focada na precisão lexical)
        texto_lexico = f"Represent this sentence for searching relevant passages: {nome}"
        textos_busca_apenas_nome.append(texto_lexico)
        
        # Cria a string 2 (Focada no contexto semântico)
        texto_semantico = f"Represent this sentence for searching relevant passages: {nome}. {descricao}"
        textos_busca_nome_e_desc.append(texto_semantico)

    # --- ETAPA 2: AS DUAS BUSCAS VETORIAIS ---
    # Usamos top_k=5 para cada uma, assim o total máximo de candidatos por entidade será 10,
    # evitando sobrecarregar o limite de tokens do LLM na Etapa 3.
    candidatos_lexicos = buscar_faiss(textos_busca_apenas_nome, index_entidades, lista_uris_entidades, encoder, top_k=5)
    candidatos_semanticos = buscar_faiss(textos_busca_nome_e_desc, index_entidades, lista_uris_entidades, encoder, top_k=5)
    
    # --- ETAPA 2.5: FUSÃO E DESDUPLICAÇÃO ---
    # Soma as duas listas e converte para conjunto (set) para remover URIs repetidas
    cand_entidades = list(set(candidatos_lexicos + candidatos_semanticos))
    
    # Monta o dicionário de contexto para o Filtro
    dicionario_corte = {uri: dict_textos_entidades.get(uri, "No description available.") for uri in cand_entidades}
    texto_candidatos_com_contexto = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)

    # ==========================================
    # ETAPA 3: FILTRO (VARIE AQUI CONFORME O TESTE)
    # ==========================================
    prompt_filtragem = f"""You are an expert in Knowledge Graph Disambiguation. 
        Given a question and a JSON dictionary of candidate DBpedia URIs (with their descriptions), select ONLY the URIs that correctly match the exact concepts in the question.

        CRITICAL RULES:
        1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
        2. DBR vs DBO: Select 'dbr:' URIs for specific entities (people, places) and 'dbo:' URIs for general concepts/classes (e.g., river, movies, mayor).
        3. Read the descriptions carefully. If a candidate does not accurately match a concept explicitly mentioned in the question, DO NOT select it.
        4. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

        Example:
        Question: Are there any rivers near the Eiffel Tower in France?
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
        Candidates Retrieved: 
        {texto_candidatos_com_contexto}
        Output:"""
    
    resposta_bruta_2 = chamar_llama(prompt_filtragem)
    padrao_uri = r'((?:dbr|dbo|dbp):[a-zA-Z0-9_\-\(\)\.\,\'\+]+)'
    uris_finais = [u.strip("',\"") for u in re.findall(padrao_uri, resposta_bruta_2) if u.strip("',\"") in dicionario_corte]

    # ==========================================
    # ETAPA FINAL: ESCRITA DO NOVO LOG ESTRUTURADO (.jsonl)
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
        pass

    # A modificação para que o avaliador incremental construa os logs e métricas:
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