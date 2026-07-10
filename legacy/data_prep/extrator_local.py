from hdt import HDTDocument
import time

print("Carregando o HDT na memória (Isso pode demorar um minutinho na primeira vez)...")
# Ele vai carregar o .hdt e usar o arquivo .hdt.index que veio no Kaggle para buscas instantâneas
documento_hdt = HDTDocument("dbpedia2016-10/dbpedia2016-10.hdt")

def obter_menu_de_relacoes_hdt(entidade_dbr):
    """
    Busca todas as propriedades que saem de uma entidade num piscar de olhos.
    """
    # Transforma o dbr: no link completo que o HDT usa
    uri_sujeito = entidade_dbr.replace("dbr:", "http://dbpedia.org/resource/")
    
    # search_triples(sujeito, predicado, objeto) -> Deixar vazio ("") funciona como uma variável SPARQL (?p)
    # Aqui pedimos: Me dê tudo onde a entidade é o Sujeito.
    triplas, cardinalidade = documento_hdt.search_triples(uri_sujeito, "", "")
    
    propriedades = set()
    for s, p, o in triplas:
        # Filtramos apenas as propriedades da ontologia (dbo) e (dbp)
        if "http://dbpedia.org/ontology/" in p:
            propriedades.add(p.replace("http://dbpedia.org/ontology/", "dbo:"))
        elif "http://dbpedia.org/property/" in p:
            propriedades.add(p.replace("http://dbpedia.org/property/", "dbp:"))
            
    # Opcional: Fazer a busca reversa (onde a entidade é o Objeto), 
    # triplas_reversas, _ = documento_hdt.search_triples("", "", uri_sujeito)
    
    return list(propriedades)

# --- TESTE DE VELOCIDADE ---
inicio = time.time()
menu = obter_menu_de_relacoes_hdt("dbr:Saraband")
fim = time.time()

print(f"Relações encontradas: {len(menu)}")
print(f"Tempo de busca local: {fim - inicio:.5f} segundos!") 
# Vai ser algo como 0.002 segundos!