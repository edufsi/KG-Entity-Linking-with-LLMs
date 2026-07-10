from hdt import HDTDocument
import json

def extrair_labels_hdt(caminho_hdt, caminho_saida_json):
    print(f"📂 Carregando índice HDT (isso é rápido)...")
    documento = HDTDocument(caminho_hdt)
    
    entidades_labels = {}
    
    # A URI exata que a DBpedia usa para dar nomes às coisas
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"
    
    print("🔍 Varrendo o grafo em busca de nomes de entidades...")
    # O HDT permite buscar (Sujeito, Predicado, Objeto).
    # Passar "" no sujeito e objeto significa "Traga Tudo"
    triplas, cardinalidade = documento.search_triples("", predicado_label, "")
    
    print(f"Encontradas ~{cardinalidade} triplas de nomes. Filtrando as em inglês...")
    
    for s, p, o in triplas:
        # A DBpedia guarda os nomes assim: '"Barack Obama"@en'
        if o.endswith('"@en'):
            # Limpa o texto: tira as aspas do início (1) e o "@en" do final (-4)
            label_limpo = o[1:-4]
            
            # Pega só o que for realmente uma entidade (resource)
            if s.startswith("http://dbpedia.org/resource/"):
                uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
                entidades_labels[uri_curta] = label_limpo
                
    print(f"✅ Extração limpa concluída: {len(entidades_labels)} entidades prontas para embedding.")
    
    with open(caminho_saida_json, 'w', encoding='utf-8') as f:
        json.dump(entidades_labels, f)

# Uso:
extrair_labels_hdt("dbpedia2016-10/dbpedia2016-10.hdt", "entidades_limpas.json")