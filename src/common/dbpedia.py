import re


DBPEDIA_URI_PATTERN = re.compile(
    r"(http://dbpedia\.org/(?:resource|ontology|property)/[a-zA-Z0-9_\-\(\)\.\,'\+%]+)"
)


def normalizar_uri(uri):
    if not uri:
        return ""

    uri = str(uri).strip().strip("<>")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    return uri.strip()


def expandir_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("dbr:"):
        return uri.replace("dbr:", "http://dbpedia.org/resource/", 1)
    if uri.startswith("dbo:"):
        return uri.replace("dbo:", "http://dbpedia.org/ontology/", 1)
    if uri.startswith("dbp:"):
        return uri.replace("dbp:", "http://dbpedia.org/property/", 1)
    return uri


def eh_entidade(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbr:") or (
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
    return list(dict.fromkeys(normalizar_uri(uri) for uri in encontradas))
