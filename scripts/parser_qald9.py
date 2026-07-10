import json
import re

# Dicionário de prefixos comuns do DBpedia.
# Útil caso a query do QALD use um prefixo sem declará-lo com "PREFIX" no topo.
DEFAULT_PREFIXES = {
    "dbo": "http://dbpedia.org/ontology/",
    "dbr": "http://dbpedia.org/resource/",
    "res": "http://dbpedia.org/resource/",
    "dbp": "http://dbpedia.org/property/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "dct": "http://purl.org/dc/terms/",
    "dbc": "http://dbpedia.org/resource/Category:",
    "onto": "http://dbpedia.org/ontology/"
}



def limpar_uris_padrao(lista_uris):
    uris_limpas = []
    for uri in lista_uris:
        # Ignora YAGO e Categorias se você não tem eles no seu índice
        if "/yago/" in uri or "/Category:" in uri:
            continue
        # Ignora o Dublin Core ou sintaxes estruturais do RDF (se desejar)
        if "purl.org" in uri or "1999/02/22-rdf-syntax-ns" in uri:
            continue
        uris_limpas.append(uri)
    return uris_limpas



def extrair_uris_sparql(sparql_query, limpar_uris=True):
    """
    Analisa uma query SPARQL e extrai todas as URIs de entidades, propriedades e ontologias.
    """
    uris = set()
    
    # 1. Capturar declarações PREFIX na query (Ex: PREFIX dbo: <http://...>)
    prefix_matches = re.findall(r'PREFIX\s+([a-zA-Z0-9_-]+):\s*<([^>]+)>', sparql_query, re.IGNORECASE)
    prefixes = DEFAULT_PREFIXES.copy()
    for prefix, uri in prefix_matches:
        prefixes[prefix] = uri
        
    # Remover o cabeçalho PREFIX para analisar apenas o corpo da query
    body = re.sub(r'PREFIX\s+[a-zA-Z0-9_-]+:\s*<[^>]+>', '', sparql_query, flags=re.IGNORECASE)
    
    # 2. Capturar URIs explícitas entre < > (Ex: <http://dbpedia.org/resource/Germany>)
    explicit_uris = re.findall(r'<([^>]+)>', body)
    uris.update(explicit_uris)
    
    # 3. Capturar URIs com prefixo (Ex: onto:Mountain, res:Vietnam_War)
    # O negative lookbehind (?<!<) garante que não vamos pegar 'http:algumacoisa' dentro de uma tag explícita
    prefixed_matches = re.findall(r'(?<!<)\b([a-zA-Z0-9_-]+):([a-zA-Z0-9_.-]+)\b', body)
    for prefix, suffix in prefixed_matches:
        if prefix in prefixes:
            uris.add(prefixes[prefix] + suffix)
            
    # 4. Tratar o atalho especial 'a' do SPARQL (que significa rdf:type)
    if re.search(r'\s+a\s+', body):
        uris.add("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    
    if limpar_uris:
        return limpar_uris_padrao(list(uris))
    else:
        return list(uris)

def converter_qald_para_lcquad(caminho_entrada, caminho_saida, limpar_uris=True):
    """
    Lê o JSON do QALD, transforma os dados e salva no novo formato.
    """
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        qald_data = json.load(f)
    
    qald_questions = qald_data.get('questions', qald_data)

    # Se o dataset inteiro estiver encapsulado na chave "questions", ajuste aqui.
    # Ex: qald_data = qald_data.get('questions', qald_data)
        
    dataset_convertido = []
    
    for item in qald_questions:

        print(item)
        print("=====================================")
        # Pega o ID
        item_id = item.get('id', '')
        
        # Encontra a pergunta em inglês na lista de idiomas
        pergunta_en = ""
        for q in item.get('question', []):
            if q.get('language') == 'en':
                pergunta_en = q.get('string', '').strip()
                break
                
        # Pega a query SPARQL
        query_sparql = item.get('query', {}).get('sparql', '')
        
        # Extrai as URIs
        target_uris = extrair_uris_sparql(query_sparql, limpar_uris=limpar_uris)
        
        # Constrói o objeto no novo formato
        novo_item = {
            "id": str(item_id),
            "question": pergunta_en,
            "target_uris": target_uris
        }
        
        dataset_convertido.append(novo_item)
        
    # Salva o resultado
    with open(caminho_saida, 'w', encoding='utf-8') as f:
        json.dump(dataset_convertido, f, indent=4, ensure_ascii=False)
        
    print(f"Sucesso! {len(dataset_convertido)} perguntas processadas e salvas em {caminho_saida}.")

# ==========================================
# EXECUÇÃO DO SCRIPT
# ==========================================
if __name__ == "__main__":
    # Substitua pelos caminhos dos seus arquivos reais
    arquivo_entrada = "qald-9-test-multilingual.json" 
    arquivo_saida = "qald-9-test-limpo.json"
    limpar_uris_padrao = True
    
    # Crie um arquivo qald_9.json de teste ou aponte para o original e rode:
    converter_qald_para_lcquad(arquivo_entrada, arquivo_saida, limpar_uris_padrao)