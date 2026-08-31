import json
from src.common.dbpedia import eh_entidade, eh_relacao, extrair_uris_dbpedia, normalizar_uri
import re

def extrair_uris_do_sparql(sparql):
    """
    Mapeia os PREFIX declarados, expande as variáveis na query 
    e então extrai as URIs da DBpedia.
    """
    if not sparql:
        return []

    # 1. Extrair os mapeamentos do cabeçalho da query
    prefix_pattern = re.compile(r"PREFIX\s+([a-zA-Z0-9_\-]+)\s*:\s*<([^>]+)>", re.IGNORECASE)
    prefix_dict = {}
    for match in prefix_pattern.finditer(sparql):
        prefix_dict[match.group(1)] = match.group(2)

    # 2. Adicionar prefixos padrão implícitos (muito comum em QALD não declarar todos)
    fallbacks = {
        "res": "http://dbpedia.org/resource/",
        "dbr": "http://dbpedia.org/resource/",
        "dbo": "http://dbpedia.org/ontology/",
        "dbp": "http://dbpedia.org/property/",
        "dbc": "http://dbpedia.org/resource/Category:",
        "yago": "http://dbpedia.org/class/yago/"
    }
    for k, v in fallbacks.items():
        if k not in prefix_dict:
            prefix_dict[k] = v

    # 3. Expandir os prefixos encontrados no meio da query
    # Procura algo como 'dbc:Assassins_of_Julius_Caesar' (ignora a palavra PREFIX)
    termo_prefixado_pattern = re.compile(r"(?<!PREFIX )([a-zA-Z0-9_\-]+):([a-zA-Z0-9_\-\(\)\.\,'\+%]+)")
    
    sparql_expandido = sparql
    for match in termo_prefixado_pattern.finditer(sparql):
        prefixo = match.group(1)
        termo = match.group(2)
        
        if prefixo in prefix_dict:
            url_completa = f"<{prefix_dict[prefixo]}{termo}>"
            # Substitui o prefixado pela URL completa expandida
            string_original = f"{prefixo}:{termo}"
            sparql_expandido = sparql_expandido.replace(string_original, url_completa)

    # 4. Agora que tudo foi expandido para 'http://...', roda o seu regex original
    return extrair_uris_dbpedia(sparql_expandido)


def carregar_dataset(caminho_dataset):
    """Lê o arquivo original do QALD-9 e devolve uma lista unificada

    padronizada exatamente no mesmo formato do LC-QuAD.
    """
    with open(caminho_dataset, "r", encoding="utf-8") as f:
        dados_originais = json.load(f)

    # O QALD-9 costuma encapsular a lista dentro de uma chave "questions"
    questoes = dados_originais.get(
        "questions",
        dados_originais if isinstance(dados_originais, list) else [],
    )

    dataset_padronizado = []
    for i, item in enumerate(questoes):
        # 1. Extração do ID
        id_questao = str(item.get("id", i))

        # 2. Extração da pergunta (QALD é multilíngue, buscamos o inglês 'en')
        pergunta_en = ""
        for q in item.get("question", []):
            if q.get("language") == "en":
                pergunta_en = q.get("string", "").strip()
                break

        # Fallback: Se não achar 'en', pega a primeira disponível
        if not pergunta_en and item.get("question"):
            pergunta_en = item["question"][0].get("string", "").strip()

        # 3. Extração das URIs a partir do SPARQL
        query_obj = item.get("query", {})
        sparql_str = (
            query_obj.get("sparql", "")
            if isinstance(query_obj, dict)
            else str(query_obj)
        )

        uris_cruas = extrair_uris_do_sparql(sparql_str)

        # Append no formato estritamente padronizado
        dataset_padronizado.append(
            {
                "id": id_questao,
                "pergunta": pergunta_en,
                "uris_esperadas": [normalizar_uri(u) for u in uris_cruas],
            }
        )

    return dataset_padronizado
