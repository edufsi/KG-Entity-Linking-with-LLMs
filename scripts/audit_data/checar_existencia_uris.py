import json
import requests
import re

def checar_uri_existe(uri, endpoint_url):
    """Verifica se a URI aparece como sujeito, predicado ou objeto no grafo local."""
    query_ask = f"ASK WHERE {{ {{ <{uri}> ?p ?o }} UNION {{ ?s <{uri}> ?o }} UNION {{ ?s ?p <{uri}> }} }}"
    try:
        resposta = requests.get(
            endpoint_url,
            params={"query": query_ask, "format": "json"},
            headers={"Accept": "application/sparql-results+json"},
            timeout=5
        )
        if resposta.status_code == 200:
            dados = resposta.json()
            return dados.get("boolean", False)
    except:
        pass
    return False

def validar_todas_uris_dataset(caminho_dataset, caminho_relatorio):
    print(f"📂 Carregando dataset: {caminho_dataset}")
    try:
        with open(caminho_dataset, 'r', encoding='utf-8') as f:
            dataset = json.load(f)
    except Exception as e:
        print(f"Erro ao ler o dataset: {e}")
        return

    endpoint_url = "http://localhost:8890/sparql"
    
    # Dicionário para não consultar a mesma URI múltiplas vezes no banco
    cache_uris = {}
    relatorio = []
    
    total_perguntas = len(dataset)
    
    print(f"🚀 Iniciando verificação cirúrgica de URIs para {total_perguntas} queries...\n")
    
    for i, item in enumerate(dataset):
        id_pergunta = item.get("_id", str(i))
        query = item.get("sparql_query", "").strip()
        
        if i % 100 == 0:
            print(f"⏳ Progresso: {i}/{total_perguntas} analisadas...")
            
        # Extrai tudo que parece uma URI dentro da query SPARQL
        uris_na_query = set(re.findall(r'<(http[^>]+)>', query))
        
        uris_existem = []
        uris_nao_existem = []
        
        for uri in uris_na_query:
            # Consulta o cache antes de bater no Virtuoso
            if uri not in cache_uris:
                cache_uris[uri] = checar_uri_existe(uri, endpoint_url)
            
            if cache_uris[uri]:
                uris_existem.append(uri)
            else:
                uris_nao_existem.append(uri)
        
        # Só adiciona no relatório as queries que de fato possuíam alguma URI
        if uris_na_query:
            relatorio.append({
                "id": id_pergunta,
                "query": query,
                "uris_existentes": uris_existem,
                "uris_faltantes": uris_nao_existem
            })

    # === CÁLCULO DO RESUMO GLOBAL ===
    total_uris_unicas = len(cache_uris)
    uris_unicas_existem = sum(1 for existe in cache_uris.values() if existe)
    uris_unicas_faltantes = total_uris_unicas - uris_unicas_existem

    print("\n" + "="*40)
    print("📊 RESUMO DE URIs (Únicas no Dataset)")
    print("="*40)
    print(f"Total de URIs únicas extraídas: {total_uris_unicas}")
    print(f"✅ URIs que EXISTEM no grafo  : {uris_unicas_existem}")
    print(f"⚠️ URIs FALTANTES no grafo    : {uris_unicas_faltantes}")
    print("="*40)

    # Salva o relatório detalhado
    with open(caminho_relatorio, 'w', encoding='utf-8') as f:
        json.dump(relatorio, f, indent=2, ensure_ascii=False)
        
    print(f"\n💾 Relatório salvo em: {caminho_relatorio}")

# Exemplo de uso:
validar_todas_uris_dataset('datasets/lcquad1/train-data.json', 'relatorio_uris_detalhado_train.json')
