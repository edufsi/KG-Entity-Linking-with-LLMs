import time
from rdflib import Graph
from rdflib_hdt import HDTStore

# ==========================================
# CONFIGURAÇÕES
# ==========================================
ARQUIVO_SAIDA = "vocabulario_universal_local.txt"
# ⚠️ COLOQUE O CAMINHO EXATO DO SEU HDT AQUI:
CAMINHO_HDT = "dbpedia2016-10/dbpedia2016-10.hdt" 

def extrair_vocabulario_local():
    print(f"⏳ Carregando {CAMINHO_HDT} na memória...")
    store = HDTStore(CAMINHO_HDT)
    graph = Graph(store)
    print("✅ Grafo carregado com sucesso!\n")

    todas_relacoes = set()
    inicio = time.time()

    # A grande vantagem de rodar local: não precisamos particionar por letras!
    # Pedimos de uma só vez todas as instâncias que se declaram como propriedades.
    query_propriedades = """
    PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
    PREFIX owl: <http://www.w3.org/2002/07/owl#>

    SELECT DISTINCT ?p WHERE {
        { ?p a rdf:Property }
        UNION
        { ?p a owl:ObjectProperty }
        UNION
        { ?p a owl:DatatypeProperty }
    }
    """

    print("🔍 Extraindo TODAS as propriedades em uma única query (Isto pode levar alguns segundos)...")
    resultados = graph.query(query_propriedades)

    print("🧹 Formatando e limpando as URIs...")
    for row in resultados:
        # row[0] contém o valor da variável ?p
        uri = str(row[0])
        
        # Limpeza e Padronização
        if uri.startswith("http://dbpedia.org/ontology/"):
            uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
        elif uri.startswith("http://dbpedia.org/property/"):
            uri = uri.replace("http://dbpedia.org/property/", "dbp:")
        elif uri == "http://www.w3.org/1999/02/22-rdf-syntax-ns#type":
            uri = "rdf:type"
        elif uri.startswith("http://xmlns.com/foaf/0.1/"):
            uri = uri.replace("http://xmlns.com/foaf/0.1/", "foaf:")
            
        todas_relacoes.add(uri)

    # Salva o arquivo final
    with open(ARQUIVO_SAIDA, 'w', encoding='utf-8') as f:
        # Ordenamos alfabeticamente para facilitar a leitura humana e a busca binária
        for relacao in sorted(todas_relacoes):
            f.write(f"{relacao}\n")

    fim = time.time()
    print("\n" + "="*50)
    print(f"🚀 Extração Local Concluída em {fim - inicio:.2f} segundos!")
    print(f"🎯 Total de Relações Universais encontradas: {len(todas_relacoes)}")
    print(f"📁 O vocabulário universal foi salvo em: {ARQUIVO_SAIDA}")
    print("="*50)

if __name__ == "__main__":
    extrair_vocabulario_local()