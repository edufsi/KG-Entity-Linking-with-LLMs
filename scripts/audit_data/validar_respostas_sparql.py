import json
import requests
import time
import re

def checar_uri_existe(uri, endpoint_url):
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

def validar_respostas_sparql(caminho_dataset, caminho_relatorio, max_resultados_salvos=5):
    print(f"📂 Carregando dataset: {caminho_dataset}")
    try:
        with open(caminho_dataset, 'r', encoding='utf-8') as f:
            dataset = json.load(f)
    except Exception as e:
        print(f"Erro ao ler o dataset: {e}")
        return

    endpoint_url = "http://localhost:8890/sparql"
    
    total_perguntas = len(dataset)
    com_resposta = 0
    sem_resposta = 0
    com_erro = 0
    
    relatorio_geral = []

    print(f"🚀 Iniciando validação profunda de {total_perguntas} queries...\n")

    for i, item in enumerate(dataset):
        id_pergunta = item.get("_id", str(i))
        query = item.get("sparql_query", "").strip()
        
        if i % 100 == 0:
            print(f"⏳ Progresso: {i}/{total_perguntas} analisadas...")

        if not query:
            com_erro += 1
            relatorio_geral.append({
                "id": id_pergunta, 
                "status": "Erro", 
                "motivo": "Query vazia", 
                "query": query
            })
            continue

        try:
            resposta = requests.get(
                endpoint_url,
                params={"query": query, "format": "json"},
                headers={"Accept": "application/sparql-results+json"},
                timeout=30 
            )

            if resposta.status_code == 200:
                dados = resposta.json()
                resultados = dados.get("results", {}).get("bindings", [])
                
                if len(resultados) > 0:
                    com_resposta += 1
                    
                    # Salva o sucesso no relatório com uma amostra dos resultados
                    relatorio_geral.append({
                        "id": id_pergunta,
                        "status": "Sucesso",
                        "total_retornado": len(resultados),
                        "amostra_resultados": resultados[:max_resultados_salvos],
                        "query": query
                    })
                else:
                    sem_resposta += 1
                    
                    uris_na_query = set(re.findall(r'<(http[^>]+)>', query))
                    uris_faltantes = []
                    
                    for uri in uris_na_query:
                        if not checar_uri_existe(uri, endpoint_url):
                            uris_faltantes.append(uri)
                    
                    relatorio_geral.append({
                        "id": id_pergunta,
                        "status": "Vazia",
                        "uris_fantasma": uris_faltantes, 
                        "query": query
                    })
            else:
                com_erro += 1
                erro_texto = resposta.text[:250].strip()
                print(f"\n🚨 [ERRO na Query ID {id_pergunta}] HTTP {resposta.status_code}: {erro_texto}\n")
                
                relatorio_geral.append({
                    "id": id_pergunta,
                    "status": "Erro",
                    "motivo": f"HTTP {resposta.status_code}: {erro_texto}",
                    "query": query
                })

        except requests.exceptions.RequestException as e:
            com_erro += 1
            print(f"\n🚨 [ERRO na Query ID {id_pergunta}] Falha de conexão/Timeout: {str(e)}\n")
            relatorio_geral.append({
                "id": id_pergunta,
                "status": "Erro",
                "motivo": f"Falha de conexão: {str(e)}",
                "query": query
            })
            time.sleep(2)

    print("\n" + "="*40)
    print("📊 RESUMO DA AUDITORIA")
    print("="*40)
    print(f"Total de queries             : {total_perguntas}")
    print(f"✅ Com resposta (Sucesso)    : {com_resposta}")
    print(f"⚠️ Sem resposta (Vazias)     : {sem_resposta}")
    print(f"❌ Com erro (Sintaxe/Falha)  : {com_erro}")
    print("="*40)

    if relatorio_geral:
        with open(caminho_relatorio, 'w', encoding='utf-8') as f:
            json.dump(relatorio_geral, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Relatório detalhado salvo em: {caminho_relatorio}")

# Exemplo de uso:
validar_respostas_sparql('datasets/lcquad1/train-data.json', 'relatorio_lcquad1_completo_train.json', max_resultados_salvos=5)