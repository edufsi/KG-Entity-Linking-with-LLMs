import json
import urllib.parse
import urllib.request
import nltk
from nltk.tokenize import sent_tokenize

def _query_sparql(endpoint_url, query):
    """Envia a query via HTTP GET/POST para o Virtuoso."""
    params = urllib.parse.urlencode({'query': query, 'format': 'application/json'})
    url = f"{endpoint_url}?{params}"
    
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as response:
            res = json.loads(response.read().decode())
            return res['results']['bindings']
    except Exception as e:
        print(f"❌ Erro na Query SPARQL: {e}")
        return []

def _extrair_sentencas(texto_abstract, max_sentencas=1, limite_seguranca_chars=500):
    if not texto_abstract: return ""
    try:
        sentencas = sent_tokenize(texto_abstract)
    except LookupError:
        nltk.download('punkt')
        sentencas = sent_tokenize(texto_abstract)
        
    texto_final = " ".join(sentencas[:max_sentencas])
    if len(texto_final) > limite_seguranca_chars:
        texto_final = texto_final[:limite_seguranca_chars].rsplit(' ', 1)[0] + "..."
    return texto_final

def construct_dataset(source, output_path, max_chars=1000):
    """
    Interface obrigatória do extrator.
    :param source: URL do Endpoint SPARQL (Ex: http://localhost:8890/sparql)
    :param output_path: Caminho para salvar o json de saída
    """
    print(f"🌐 [Virtuoso Extractor] Conectando ao endpoint: {source}")
    entidades_prontas = {}
    
    # 1. Classes da Ontologia (dbo:)
    print("🔍 [Virtuoso Extractor] Buscando Classes (dbo:)...")
    query_classes = """
        SELECT ?uri ?label ?comment
        WHERE {
            ?uri a <http://www.w3.org/2002/07/owl#Class> .
            ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
            ?uri <http://www.w3.org/2000/01/rdf-schema#comment> ?comment .
            FILTER (lang(?label) = 'en' && lang(?comment) = 'en')
            FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/ontology/"))
        }
    """
    for row in _query_sparql(source, query_classes):
        uri = row['uri']['value'].replace("http://dbpedia.org/ontology/", "dbo:")
        if uri.replace("dbo:", "")[0].isupper(): # Regra de capitalização
            entidades_prontas[uri] = {
                "label": row['label']['value'],
                "descricao": _extrair_sentencas(row['comment']['value'], 2, max_chars)
            }
            
    # 2. Recursos (dbr:) com paginação
    print("🔍 [Virtuoso Extractor] Buscando Recursos (dbr:) em lotes...")
    limit = 200000
    offset = 0
    total_recursos = 0
    
    while True:
        print(f"   ⏳ Baixando lote: Offset {offset}...")
        query_recursos = f"""
            SELECT ?uri ?label ?abstract
            WHERE {{
                ?uri a <http://www.w3.org/2002/07/owl#Thing> .
                ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
                ?uri <http://dbpedia.org/ontology/abstract> ?abstract .
                FILTER (lang(?label) = 'en' && lang(?abstract) = 'en')
                FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/resource/"))
            }}
            OFFSET {offset}
            LIMIT {limit}
        """
        resultados = _query_sparql(source, query_recursos)
        if not resultados:
            break # Acabaram as páginas
            
        for row in resultados:
            uri = row['uri']['value'].replace("http://dbpedia.org/resource/", "dbr:")
            entidades_prontas[uri] = {
                "label": row['label']['value'],
                "descricao": _extrair_sentencas(row['abstract']['value'], 1, max_chars)
            }
            total_recursos += 1
            
        offset += limit

    # 3. Auditoria e Limpeza
    print("🧹 [Virtuoso Extractor] Realizando auditoria de qualidade...")
    entidades_finais = {}
    stats_validas = 0

    for uri, dados in entidades_prontas.items():
        label = dados.get("label", "").strip()
        descricao = dados.get("descricao", "").strip()
        
        if not descricao or len(descricao) <= 3 or descricao.lower() == label.lower():
            continue
            
        entidades_finais[uri] = f"{label}: {descricao}"
        stats_validas += 1

    print(f"💾 [Virtuoso Extractor] Salvando {stats_validas} entidades validadas em {output_path}...")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(entidades_finais, f, ensure_ascii=False, indent=2)
        
    print("🚀 [Virtuoso Extractor] Concluído!")