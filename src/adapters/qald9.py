import json
from src.common.dbpedia import eh_entidade, eh_relacao, extrair_uris_dbpedia, normalizar_uri


def extrair_uris_do_sparql(sparql):
    """Extrai todas as URIs da DBpedia (entidades, ontologias e propriedades)

    de dentro da query SPARQL oficial do QALD-9.
    """
    if not sparql:
        return []

    return extrair_uris_dbpedia(sparql)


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
