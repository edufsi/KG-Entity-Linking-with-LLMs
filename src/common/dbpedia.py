import re

# REGEX CORRIGIDO: Agora ele enxerga o 'class/yago' dentro das queries SPARQL!
DBPEDIA_URI_PATTERN = re.compile(
    r"(http://dbpedia\.org/(?:resource/Category:|resource|ontology|property|class/yago)/[a-zA-Z0-9_\-\(\)\.\,'\+%:]+)"
)

def normalizar_uri(uri):
    if not uri:
        return ""

    uri = str(uri).strip().strip("<>")
    
    # Substituições
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://dbpedia.org/class/yago/", "yago:")
    
    # Salva-vidas de Categoria
    if uri.startswith("dbr:Category:"):
        uri = uri.replace("dbr:Category:", "dbc:")
        
    uri = uri.strip()
    
    # Salva-vidas de Prefixos Vazios
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:"]:
        return ""
        
    return uri

def expandir_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("dbc:"):
        return uri.replace("dbc:", "http://dbpedia.org/resource/Category:", 1)
    if uri.startswith("dbr:"):
        return uri.replace("dbr:", "http://dbpedia.org/resource/", 1)
    if uri.startswith("dbo:"):
        return uri.replace("dbo:", "http://dbpedia.org/ontology/", 1)
    if uri.startswith("dbp:"):
        return uri.replace("dbp:", "http://dbpedia.org/property/", 1)
    if uri.startswith("yago:"):
        return uri.replace("yago:", "http://dbpedia.org/class/yago/", 1)
    return uri

def eh_entidade(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("yago:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper()
    )

def eh_relacao(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbp:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()
    )

def extrair_uris_dbpedia(texto):
    if not texto:
        return []

    encontradas = DBPEDIA_URI_PATTERN.findall(texto)
    uris_normalizadas = [normalizar_uri(uri) for uri in encontradas]
    return list(dict.fromkeys(u for u in uris_normalizadas if u))