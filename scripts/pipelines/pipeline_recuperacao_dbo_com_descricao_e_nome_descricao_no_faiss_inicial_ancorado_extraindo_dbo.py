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
    # --- ETAPA 1: EXTRAÇÃO SIMPLES E DIRETA ---
    # ==========================================
    # O Prompt já gera nome e descrição.
    prompt_extracao = f"""You are an expert in Named Entity Recognition and Knowledge Graph Ontology alignment. Your job is to extract specific entities AND general ontological classes from the question, generating a brief Wikipedia-style description for each based strictly on the context.

    CRITICAL RULES:
    1. EXTRACT PROPER NOUNS: Extract exact names of specific places, people, organizations, or artistic works. Keep compound names together.
    2. EXTRACT ONTOLOGICAL CLASSES: Also extract key categorical nouns that represent the type of entity requested (e.g., "movie", "river", "mayor", "country", "award").
    3. IGNORE VERBS: DO NOT extract verbs, actions, or relational words (e.g., "played", "located", "created").
    4. You MUST format the output as a valid JSON object matching exactly this schema:
    {{
    "entities": [
        {{"name": "Entity 1", "description": "Brief description..."}}
    ]
    }}

    Example:
    Question: Who played the character Neo in the science fiction movie The Matrix?
    Output:
    {{
    "entities": [
        {{
            "name": "Neo",
            "description": "A fictional character from the Matrix fiction movie."
        }},
        {{
            "name": "The Matrix",
            "description": "A specific science fiction film."
        }},
        {{
            "name": "movie",
            "description": "A category of visual art used to simulate experiences."
        }}
    ]
    }}
    Question: {pergunta}"""

    resposta_bruta_1 = chamar_llama(prompt_extracao)
    # 'entidades_json' contém a estrutura rica: [{"name": "...", "description": "..."}, ...]
    entidades_json = extrair_json_seguro(resposta_bruta_1).get('entities', [])

# ==========================================
    # --- ETAPA 1.5 e 2: ENSEMBLE FAISS (Lexical + Semântico) ---
    # ==========================================
    textos_busca_lexica = []
    textos_busca_semantica = []
    nomes_ancora = [] 
    
    for ent in entidades_json:
        nome = ent.get("name", "")
        descricao = ent.get("description", "")
        if nome:
            nomes_ancora.append(nome)
            
            # 1. Foco Lexical (Garante a precisão do nome próprio)
            textos_busca_lexica.append(f"Represent this sentence for searching relevant passages: {nome}")
            
            # 2. Foco Semântico (Garante o recall contextual)
            # Obs: Se não houver descrição, ele busca só pelo nome de novo, sem problemas.
            textos_busca_semantica.append(f"Represent this sentence for searching relevant passages: {nome}. {descricao}")

    # Executa as duas buscas vetoriais independentes
    # Baixamos o top_k para 10 em cada para manter um teto seguro (~20 candidatos por entidade) 
    # e não estourar a janela de contexto da LLM 2.
    cand_lexicos = buscar_faiss(textos_busca_lexica, index_entidades, lista_uris_entidades, encoder, top_k=8)
    cand_semanticos = buscar_faiss(textos_busca_semantica, index_entidades, lista_uris_entidades, encoder, top_k=8)

    # ==========================================
    # --- ETAPA 2 e 2.5: CORTE E CONTEXTO ---
    # ==========================================

    # Funde as listas e remove as duplicatas (URIs que apareceram em ambas as buscas)
    cand_entidades = list(set(cand_lexicos + cand_semanticos))

    # Monta o dicionário com os textos das URIs recuperadas
    dicionario_corte = {uri: dict_textos_entidades.get(uri, "No description available.") for uri in cand_entidades}
    texto_candidatos_com_contexto = json.dumps(dicionario_corte, indent=2, ensure_ascii=False)

    # CORREÇÃO: Prepara a âncora RICA (Nome + Descrição Gerada)
    texto_ancora_rica = json.dumps(entidades_json, indent=2, ensure_ascii=False)

    # ==========================================
    # --- ETAPA 3: FILTRO ANCORADO (RICO) ---
    # ==========================================
    # CORREÇÃO: Prompt atualizado para instruir o uso de nomes E descrições na âncora.
    prompt_filtragem = f"""You are an expert in Knowledge Graph Disambiguation. Given a question, the specific concepts extracted from it (with their contextual descriptions), and a dictionary of candidate DBpedia URIs, select ONLY the URIs that correctly represent the extracted concepts.

CRITICAL RULES:
1. You MUST select ONLY from the provided Candidates list. Do not invent URIs.
2. STRICT CONCEPT MATCHING: Use the "Extracted Concepts" and their generated descriptions as your absolute guide. Map the candidates ONLY to these specific entities based on both name and semantic context.
3. Choose the most specific and accurate URI for the context (e.g., if the question is about a movie, choose the URI ending in _(film)).
4. THE ESCAPE HATCH: If no candidate accurately matches an extracted concept (considering the generated description), ignore it. Do not force a bad match.
5. Return ONLY a flat JSON array of strings containing the selected URIs. No explanations.

Example:
Question: Where is the Eiffel Tower located in Paris?
Extracted Concepts (Your anchor):
[
  {{
    "name": "Eiffel Tower",
    "description": "A wrought-iron lattice tower on the Champ de Mars in Paris, France."
  }},
  {{
    "name": "Paris",
    "description": "The capital and most populous city of France."
  }}
]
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
{texto_ancora_rica}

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
    
    # Mantemos o log com as entidades completas geradas
    log_item = {
        "pergunta": pergunta,
        "etapa_1_extracao": {
            "prompt_enviado": prompt_extracao,
            "resposta_bruta_llm": resposta_bruta_1,
            "entidades_geradas": entidades_json # Já contém nome e descrição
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