import re
import time
import json
import logging
import ollama
from tqdm import tqdm
from hdt import HDTDocument

# ==========================================
# CONFIGURAÇÕES
# ==========================================
CAMINHO_HDT = "dbpedia2016-10/dbpedia2016-10.hdt"
ARQUIVO_ENTRADA = "teste_recuperacao_entidades_ollama.json"
ARQUIVO_SAIDA_LOG = "log_avaliacao_rag_ollama.txt"
MODELO_OLLAMA = "llama3.1"
TOP_K_LLM = 15

# Objeto global do HDT (vamos iniciar APENAS no processo principal)
documento_hdt = None

# Configurando o Log
logging.basicConfig(
    filename=ARQUIVO_SAIDA_LOG,
    level=logging.INFO,
    format='%(message)s',
    encoding='utf-8'
)

def classificar_uris(lista_uris):
    entidades = []
    relacoes_gabarito = []
    for uri in lista_uris:
        if "http://dbpedia.org/resource/" in uri:
            entidades.append(uri.replace("http://dbpedia.org/resource/", "dbr:"))
        elif "http://dbpedia.org/ontology/" in uri:
            relacoes_gabarito.append(uri.replace("http://dbpedia.org/ontology/", "dbo:"))
        elif "http://dbpedia.org/property/" in uri:
            relacoes_gabarito.append(uri.replace("http://dbpedia.org/property/", "dbp:"))
    return entidades, relacoes_gabarito



def obter_vizinhanca_hdt(lista_entidades):
    """
    Busca as propriedades e CLASSES de todas as entidades da pergunta.
    Retorna um dicionário: { 'dbr:Entidade1': ['dbo:rel1', 'dbo:Classe...'], ... }
    """
    menu_por_entidade = {}
    
    for entidade_dbr in lista_entidades:
        uri = entidade_dbr.replace("dbr:", "http://dbpedia.org/resource/")
        candidatos_brutos = set()
        
        try:
            # 1. Triplas de Saída (Entidade é o Sujeito)
            triplas_saida, _ = documento_hdt.search_triples(uri, "", "")
            for _, p, o in triplas_saida:
                candidatos_brutos.add(p)
                # Se for do tipo rdf:type, salvamos a Classe também! (ex: dbo:River, dbo:Person)
                if p == "http://www.w3.org/1999/02/22-rdf-syntax-ns#type" and "dbpedia.org/ontology/" in str(o):
                    candidatos_brutos.add(str(o))
                
            # 2. Triplas de Entrada (Entidade é o Objeto)
            triplas_entrada, _ = documento_hdt.search_triples("", "", uri)
            for _, p, _ in triplas_entrada:
                candidatos_brutos.add(p)
                
            # Limpeza
            formatados = []
            for item in candidatos_brutos:
                item_str = str(item)
                if "ontology" in item_str: 
                    formatados.append(item_str.replace("http://dbpedia.org/ontology/", "dbo:"))
                elif "property" in item_str: 
                    formatados.append(item_str.replace("http://dbpedia.org/property/", "dbp:"))
                    
            menu_por_entidade[entidade_dbr] = list(set(formatados))
            
        except Exception as e:
            logging.warning(f"⚠️ Erro ao buscar no HDT a entidade {entidade_dbr}: {e}")
            menu_por_entidade[entidade_dbr] = []
            
    return menu_por_entidade



def obter_relacoes_hdt(entidade_dbr):
    uri = entidade_dbr.replace("dbr:", "http://dbpedia.org/resource/")
    propriedades_brutas = set()
    try:
        triplas_saida, _ = documento_hdt.search_triples(uri, "", "")
        for _, p, _ in triplas_saida: propriedades_brutas.add(p)
        triplas_entrada, _ = documento_hdt.search_triples("", "", uri)
        for _, p, _ in triplas_entrada: propriedades_brutas.add(p)
        
        props_formatadas = []
        for p in propriedades_brutas:
            if "ontology" in p: props_formatadas.append(p.replace("http://dbpedia.org/ontology/", "dbo:"))
            elif "property" in p: props_formatadas.append(p.replace("http://dbpedia.org/property/", "dbp:"))
        
        return props_formatadas
    except Exception as e:
        logging.warning(f"⚠️ Erro ao buscar no HDT: {e}")
        return []

def filtrar_relacoes_com_llm(pergunta, menu_por_entidade):
    """Pede ao Ollama para selecionar as relações analisando entidade por entidade."""
    
    # Monta a string do cardápio visualmente separada
    texto_cardapio = ""
    todas_candidatas = []
    for ent, relacoes in menu_por_entidade.items():
        texto_cardapio += f"- {ent}: {relacoes}\n"
        todas_candidatas.extend(relacoes)
        
    if not todas_candidatas: return []

    prompt = f"""You are a Knowledge Graph expert mapping a natural language question to DBpedia predicates and classes.
You MUST output a valid JSON object with a single key "relations" containing a list of strings.

### INSTRUCTIONS ###
1. Read the User Question.
2. Review the Candidate Relations and Classes available for EACH entity.
3. Be generous! Select ALL predicates and classes (up to {TOP_K_LLM}) that could possibly form the logical path to answer the question. Do not just pick one if the question requires multiple hops or types.

### EXAMPLES ###
Question: "What layout can be found in cars similar to the Subaru Outback?"
Candidate Menu:
- dbr:Subaru_Outback: ['dbp:related', 'dbo:layout', 'dbo:Automobile', 'dbo:manufacturer']
Output: {{"relations": ["dbp:related", "dbo:layout", "dbo:Automobile"]}}

Question: "Which series has an episode called The lost special and also a character named Sherlock Holmes?"
Candidate Menu:
- dbr:The_Lost_Special: ['dbo:series', 'dbp:series']
- dbr:Sherlock_Holmes: ['dbp:characters', 'dbo:creator']
Output: {{"relations": ["dbo:series", "dbp:series", "dbp:characters"]}}

### YOUR TURN ###
Question: "{pergunta}"
Candidate Menu:
{texto_cardapio}

Output ONLY the JSON object. No explanations.
"""
    try:
        resposta = ollama.chat(
            model=MODELO_OLLAMA,
            messages=[{'role': 'user', 'content': prompt}],
            options={'temperature': 0.1}
        )
        
        texto_resposta = resposta['message']['content']
        match = re.search(r'\{.*\}', texto_resposta, re.DOTALL)
        if not match: return []
            
        dados_json = json.loads(match.group(0))
        relacoes_escolhidas = dados_json.get("relations", [])
        
        return [r for r in relacoes_escolhidas if r in todas_candidatas][:TOP_K_LLM]
        
    except Exception:
        return []

def rodar_avaliacao_rag():
    print(f"📂 Lendo dataset de: {ARQUIVO_ENTRADA}")
    with open(ARQUIVO_ENTRADA, 'r', encoding='utf-8') as f:
        dados = json.load(f)

    open(ARQUIVO_SAIDA_LOG, 'w', encoding='utf-8').close()
    logging.info(f"=== INÍCIO DA AVALIAÇÃO OLLAMA RAG ({MODELO_OLLAMA}) ===")
    logging.info(f"Top-K Permitido: {TOP_K_LLM}\n")

    stats = {"total_avaliadas": 0, "sucesso_rag": 0, "falha_rag": 0, "entidade_sem_relacao": 0}
    inicio_geral = time.time()

    for item in tqdm(dados, desc="Avaliando RAG com Ollama"):
        id_pergunta = item.get("id", "N/A")
        pergunta = item.get("question", "")
        target_uris = item.get("target_uris", [])
        
        entidades, relacoes_gabarito = classificar_uris(target_uris)

        if not entidades or not relacoes_gabarito: continue
            
        stats["total_avaliadas"] += 1
        entidade_alvo = entidades[0]
        
        inicio_query = time.time()
        menu_hdt = obter_vizinhanca_hdt(entidades)  # Passa a lista toda
        
        # Junta tudo para checar se o menu ficou vazio
        todas_candidatas_hdt = [item for sublist in menu_hdt.values() for item in sublist]
        if not todas_candidatas_hdt:
            stats["entidade_sem_relacao"] += 1
            continue

        relacoes_llm = filtrar_relacoes_com_llm(pergunta, menu_hdt)

        fim_query = time.time()
        
        acertou_tudo = all(rel_gab in relacoes_llm for rel_gab in relacoes_gabarito)
        
        if acertou_tudo:
            stats["sucesso_rag"] += 1
            status = "✅ SUCESSO"
        else:
            stats["falha_rag"] += 1
            status = "❌ FALHA (Alvo Perdido)"
            
        log_msg = (
            f"\n{status} | ID: {id_pergunta} | Tempo: {fim_query - inicio_query:.2f}s\n"
            f" 📝 Pergunta: {pergunta}\n"
            f" 🎯 Gabarito Esperado: {relacoes_gabarito}\n"
            f" 📦 Total Extraído (HDT): {len(todas_candidatas_hdt)} relações\n"
            f" 🤖 Escolhas do Ollama (Top-{len(relacoes_llm)}): {relacoes_llm}"
        )
        logging.info(log_msg)

    tempo_total = time.time() - inicio_geral

    relatorio = (
        f"\n" + "="*50 + "\n"
        f"📊 RESULTADOS FINAIS DA AVALIAÇÃO RAG\n"
        f"="*50 + "\n"
        f"Tempo Total de Processamento : {tempo_total/60:.2f} minutos\n"
        f"Questões Avaliadas           : {stats['total_avaliadas']}\n"
        f"✅ Recall do Retriever       : {(stats['sucesso_rag'] / max(1, stats['total_avaliadas'])) * 100:.2f}%\n"
        f"❌ Falhas de Filtragem (LLM) : {stats['falha_rag']}\n"
        f"👻 Entidades Vazias no HDT   : {stats['entidade_sem_relacao']}\n"
        f"="*50
    )
    logging.info(relatorio)
    
if __name__ == "__main__":
    # A PROTEÇÃO CRUCIAL ACONTECE AQUI:
    # Carregamos o HDT estritamente no processo principal (Thread 0) do sistema operacional.
    print(f"⏳ Carregando o motor HDT ({CAMINHO_HDT})...")
    try:
        documento_hdt = HDTDocument(CAMINHO_HDT)
        print("✅ HDT carregado com sucesso!\n")
        
        # Só disparamos a avaliação se a memória C++ estiver alocada com segurança
        rodar_avaliacao_rag()
        
    except Exception as e:
        print(f"❌ Erro fatal ao carregar o HDT: {e}")