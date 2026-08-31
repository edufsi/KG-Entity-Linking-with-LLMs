import re

# REGEX: Captura URIs da Wikidata para Entidades (Q) e Propriedades (P)
# Captura entity/, prop/direct/, prop/statement/, prop/qualifier/ e prop/
WIKIDATA_URI_PATTERN = re.compile(
    r"(http://www\.wikidata\.org/(?:entity|prop(?:/direct|/statement|/qualifier)?)/[QP][0-9]+)"
)

def normalizar_uri(uri):
    if not uri:
        return ""

    uri = str(uri).strip().strip("<>")
    
    # Substituições de Propriedades (devem vir antes da substituição genérica 'prop/')
    uri = uri.replace("http://www.wikidata.org/prop/direct/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/statement/", "ps:")
    uri = uri.replace("http://www.wikidata.org/prop/qualifier/", "pq:")
    uri = uri.replace("http://www.wikidata.org/prop/", "p:")
    
    # Substituições de Entidades
    uri = uri.replace("http://www.wikidata.org/entity/", "wd:")
    
    uri = uri.strip()
    
    # Salva-vidas de Prefixos Vazios
    if uri in ["wd:", "wdt:", "p:", "ps:", "pq:"]:
        return ""
        
    return uri

def expandir_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("wd:"):
        return uri.replace("wd:", "http://www.wikidata.org/entity/", 1)
    if uri.startswith("wdt:"):
        return uri.replace("wdt:", "http://www.wikidata.org/prop/direct/", 1)
    if uri.startswith("ps:"):
        return uri.replace("ps:", "http://www.wikidata.org/prop/statement/", 1)
    if uri.startswith("pq:"):
        return uri.replace("pq:", "http://www.wikidata.org/prop/qualifier/", 1)
    if uri.startswith("p:"):
        return uri.replace("p:", "http://www.wikidata.org/prop/", 1)
    return uri

def eh_entidade(uri):
    uri = normalizar_uri(uri)
    # Na Wikidata, entidades sempre começam com Q (ex: wd:Q42)
    return uri.startswith("wd:Q")

def eh_relacao(uri):
    uri = normalizar_uri(uri)
    # Na Wikidata, relações (propriedades) sempre começam com P.
    # Podem ter vários prefixos dependendo de como aparecem no SPARQL.
    return any(uri.startswith(prefix + "P") for prefix in ["wdt:", "p:", "ps:", "pq:", "wd:"])

def extrair_uris_wikidata(texto):
    if not texto:
        return []

    encontradas = WIKIDATA_URI_PATTERN.findall(texto)
    uris_normalizadas = [normalizar_uri(uri) for uri in encontradas]
    
    # Retorna lista única, preservando a ordem
    return list(dict.fromkeys(u for u in uris_normalizadas if u))