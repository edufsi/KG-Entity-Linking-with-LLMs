import json
import re
# Assumindo que você salvou as funções da wikidata em src/common/wikidata.py
from src.common.wikidata import normalizar_uri, extrair_uris_wikidata

def extrair_uris_do_sparql_wikidata(sparql):
    """
    Mapeia os PREFIX declarados, expande as variáveis na query 
    e então extrai as URIs da Wikidata (Q-nodes e P-nodes).
    """
    if not sparql:
        return []

    # 1. Extrair os mapeamentos do cabeçalho da query
    prefix_pattern = re.compile(r"PREFIX\s+([a-zA-Z0-9_\-]+)\s*:\s*<([^>]+)>", re.IGNORECASE)
    prefix_dict = {}
    for match in prefix_pattern.finditer(sparql):
        prefix_dict[match.group(1)] = match.group(2)

    # 2. Adicionar prefixos padrão implícitos da Wikidata
    # O LC-QuAD 2.0 muitas vezes usa wd: e wdt: sem declará-los no PREFIX.
    fallbacks = {
        "wd": "http://www.wikidata.org/entity/",
        "wdt": "http://www.wikidata.org/prop/direct/",
        "p": "http://www.wikidata.org/prop/",
        "ps": "http://www.wikidata.org/prop/statement/",
        "pq": "http://www.wikidata.org/prop/qualifier/"
    }
    for k, v in fallbacks.items():
        if k not in prefix_dict:
            prefix_dict[k] = v

    # 3. Expandir os prefixos encontrados no meio da query
    # Procura algo como 'wd:Q42' ou 'wdt:P31' (ignora a palavra PREFIX)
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

    # 4. Agora que tudo foi expandido para 'http://www.wikidata.org/...', roda o regex da Wikidata
    return extrair_uris_wikidata(sparql_expandido)


def carregar_dataset_lcquad2(caminho_dataset):
    """
    Lê o arquivo original do LC-QuAD 2.0 e devolve uma lista unificada
    padronizada para o nosso pipeline de Entity Linking.
    """
    with open(caminho_dataset, "r", encoding="utf-8") as f:
        dados_originais = json.load(f)

    # LC-QuAD 2.0 já costuma ser uma lista direta de dicionários,
    # mas garantimos que pegaremos a lista se estiver encapsulada.
    questoes = dados_originais.get(
        "questions",
        dados_originais if isinstance(dados_originais, list) else [],
    )

    dataset_padronizado = []
    for i, item in enumerate(questoes):
        # 1. Extração do ID (No LC-QuAD 2.0 a chave costuma ser 'uid')
        id_questao = str(item.get("uid", item.get("id", i)))

        # 2. Extração da pergunta
        # Às vezes tem uma chave 'question' direta. 
        pergunta_en = item.get("question", "").strip()
        
        # Se não houver, tenta buscar na estrutura se tiver templates, mas no LC-QuAD 2 geralmente 'question' é direto.
        if not pergunta_en:
            continue # Pula se a pergunta for inválida/vazia

        # 3. Extração das URIs a partir do SPARQL
        # O LC-QuAD 2.0 tem queries da DBpedia e Wikidata na mesma base. Queremos a da Wikidata.
        sparql_str = item.get("sparql_wikidata", "")
        
        # Se por acaso o nome da chave for apenas 'sparql' (alguns forks do dataset fazem isso)
        if not sparql_str:
            sparql_str = item.get("sparql", "")

        uris_cruas = extrair_uris_do_sparql_wikidata(sparql_str)

        # Append no formato estritamente padronizado
        dataset_padronizado.append(
            {
                "id": id_questao,
                "pergunta": pergunta_en,
                # Opcional: Aqui o seu pipeline vai lidar com a lista. 
                # Você pode filtrar deixando SÓ entidades ou só propriedades se quiser:
                "uris_esperadas": [normalizar_uri(u) for u in uris_cruas if u],
            }
        )

    print(f"✅ {len(dataset_padronizado)} questões carregadas do LC-QuAD 2.0.")
    return dataset_padronizado