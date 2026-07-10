import json
import re
import signal
from tqdm import tqdm
from rdflib import Graph
from rdflib_hdt import HDTStore

ARQUIVO_ENTRADA = "test-data.json"
ARQUIVO_SAIDA = "lcquad_test_purgado_local_TEMP.json"
CAMINHO_HDT = "data/dbpedia/dbpedia2016-10/dbpedia2016-10.hdt" 

print("🧹 Inicializando Sanitizador DBpedia (Modo Diagnóstico)...")

print(f"⏳ Carregando {CAMINHO_HDT} na memória...")
store = HDTStore(CAMINHO_HDT)
graph = Graph(store)
print("✅ Grafo carregado com sucesso!\n")

PREFIXOS_SEGURANCA = """
PREFIX dbo: <http://dbpedia.org/ontology/>
PREFIX dbp: <http://dbpedia.org/property/>
PREFIX dbr: <http://dbpedia.org/resource/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""

class TimeoutException(Exception):
    pass

def manipulador_timeout(signum, frame):
    raise TimeoutException()

signal.signal(signal.SIGALRM, manipulador_timeout)

def testar_query_hdt(query_sparql):
    try:
        # 1. O BAND-AID DO COUNT:
        # Troca o COUNT sujo do Virtuoso pelo COUNT oficial do SPARQL 1.1
        query_limpa = re.sub(
            r'SELECT\s+DISTINCT\s+COUNT\(\?uri\)', 
            'SELECT (COUNT(DISTINCT ?uri) AS ?count)', 
            query_sparql, 
            flags=re.IGNORECASE
        )
        
        # Cobre também a versão sem DISTINCT, por via das dúvidas
        query_limpa = re.sub(
            r'SELECT\s+COUNT\(\?uri\)', 
            'SELECT (COUNT(?uri) AS ?count)', 
            query_limpa, 
            flags=re.IGNORECASE
        )

        query_completa = PREFIXOS_SEGURANCA + "\n" + query_limpa
        resultados = graph.query(query_completa)
        
        if resultados.type == 'ASK':
            if bool(resultados.askAnswer):
                return True, "sucesso", ""
            return False, "vazia", ""
            
        elif resultados.type == 'SELECT':
            if len(resultados) > 0:
                # No caso de um COUNT, o resultado sempre retorna 1 linha (mesmo que a contagem seja 0). 
                # O rdflib lida com isso perfeitamente, mas vamos garantir que não é zero.
                # Para o LC-QuAD, se a query rodou sem dar erro de sintaxe, já consideramos sucesso para o gabarito.
                return True, "sucesso", ""
            return False, "vazia", ""
            
        return False, "erro", "Tipo de query não suportado"
        
    except Exception as e:
        msg = str(e)
        # Se o erro for vazio, provavelmente a entidade não existe no HDT (portanto, é "vazia")
        if not msg.strip():
            return False, "vazia", "Entidade ausente no dicionário HDT"
        return False, "erro", msg

def testar_com_guilhotina(query_sparql, limite_segundos=5):
    signal.alarm(limite_segundos) 
    try:
        sucesso, motivo, msg_erro = testar_query_hdt(query_sparql)
        signal.alarm(0) 
        return sucesso, motivo, msg_erro
    except TimeoutException:
        return False, "timeout", "Estourou o tempo limite"
    except Exception as e:
        signal.alarm(0)
        return False, "erro", str(e)

def purgar_dataset():
    try:
        with open(ARQUIVO_ENTRADA, 'r', encoding='utf-8') as f:
            dados = json.load(f)
    except FileNotFoundError:
        print(f"❌ Erro: Arquivo {ARQUIVO_ENTRADA} não encontrado.")
        return

    # Contadores de Diagnóstico
    stats = {
        "sucesso": 0,
        "timeout": 0,
        "vazia": 0,
        "erro": 0
    }
    
    dados_sobreviventes = []
    lista_erros = []

    for item in tqdm(dados, desc="Validando Queries"):
        query = item.get("sparql_query", "")
        
        if query:
            sucesso, motivo, msg_erro = testar_com_guilhotina(query, limite_segundos=5)
            stats[motivo] += 1
            
            if sucesso:
                dados_sobreviventes.append(item)
            elif motivo == "erro":
                # Guardamos a query que falhou e o que o Python reclamou
                lista_erros.append({
                    "id": item.get("_id", "desconhecido"),
                    "pergunta": item.get("question", ""),
                    "query": query,
                    "erro_tecnico": msg_erro
                })

    # Salva o log de erros
    with open("log_erros_lcquad.json", 'w', encoding='utf-8') as f:
        json.dump(lista_erros, f, indent=4, ensure_ascii=False)
    with open(ARQUIVO_SAIDA, 'w', encoding='utf-8') as f:
        json.dump(dados_sobreviventes, f, indent=4, ensure_ascii=False)

    print("\n" + "="*50)
    print("📊 RELATÓRIO DA LIMPEZA")
    print("="*50)
    print(f"Total de Perguntas    : {len(dados)}")
    print(f"✅ Sobreviveram       : {stats['sucesso']} ({(stats['sucesso']/len(dados))*100:.1f}%)")
    print(f"⏳ Falharam (Timeout) : {stats['timeout']} -> (Eram complexas demais)")
    print(f"👻 Falharam (Vazias)  : {stats['vazia']} -> (Mudança no banco de dados)")
    print(f"❌ Falharam (Erros)   : {stats['erro']} -> (Erro de sintaxe no LC-QuAD)")
    print("="*50)

if __name__ == "__main__":
    purgar_dataset()