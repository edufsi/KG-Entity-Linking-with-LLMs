import sys
from hdt import HDTDocument

def main():
    if len(sys.argv) < 3:
        print("Uso: python testa_label.py <caminho_do_hdt> <uri_para_testar>")
        print("Exemplo: python testa_label.py dbpedia.hdt dbc:Writers")
        return

    caminho_hdt = sys.argv[1]
    uri = sys.argv[2]
    
    # Expansão de prefixos
    if uri.startswith("dbc:"):
        uri_completa = uri.replace("dbc:", "http://dbpedia.org/resource/Category:")
    elif uri.startswith("dbr:"):
        uri_completa = uri.replace("dbr:", "http://dbpedia.org/resource/")
    elif uri.startswith("dbo:"):
        uri_completa = uri.replace("dbo:", "http://dbpedia.org/ontology/")
    elif uri.startswith("wd:"):
        uri_completa = uri.replace("wd:", "http://www.wikidata.org/entity/")
    elif uri.startswith("wdt:"):
        uri_completa = uri.replace("wdt:", "http://www.wikidata.org/prop/direct/")
    else:
        uri_completa = uri

    print(f"📂 Carregando HDT: {caminho_hdt}")
    try:
        documento = HDTDocument(caminho_hdt)
    except Exception as e:
        print(f"❌ Erro ao carregar HDT: {e}")
        return
        
    # Predicados alvos do nosso Raio-X
    predicados = {
        "Label (rdfs:label)": "http://www.w3.org/2000/01/rdf-schema#label",
        "Comentário Ontológico (rdfs:comment)": "http://www.w3.org/2000/01/rdf-schema#comment",
        "Resumo DBpedia (dbo:abstract)": "http://dbpedia.org/ontology/abstract",
        "Descrição Wikidata (schema:description)": "http://schema.org/description"
    }
    
    print(f"\n🔍 Raio-X semântico para a URI: {uri_completa}\n")
    print("-" * 60)
    
    encontrou_algo = False
    
    for nome_predicado, uri_predicado in predicados.items():
        triplas, cardinalidade = documento.search_triples(uri_completa, uri_predicado, "")
        
        if cardinalidade > 0:
            encontrou_algo = True
            print(f"🏷️  {nome_predicado}:")
            for _, _, o in triplas:
                # Foca em imprimir as versões em inglês se houver várias, 
                # ou apenas imprime a string limpa
                if '"@en' in o:
                    print(f"   -> [EN] {o}")
                else:
                    # Limita o tamanho do print se for muito grande
                    texto_exibicao = o[:200] + "..." if len(o) > 200 else o
                    print(f"   -> {texto_exibicao}")
            print("-" * 60)
            
    if not encontrou_algo:
        print("⚠️ Nenhum Label ou Descrição conhecido foi encontrado para esta URI.")
        print("-" * 60)

if __name__ == "__main__":
    main()