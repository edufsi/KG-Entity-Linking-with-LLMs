import json
import os
import re
import time
import requests

def extrair_nome_da_uri(uri):
    """Função auxiliar para limpar e extrair um nome legível direto da URI."""
    # Pega o que vem depois da última barra ou cerquilha
    nome_bruto = uri.split("/")[-1].split("#")[-1]
    # Troca underlines por espaços
    nome_sem_underline = nome_bruto.replace("_", " ")
    # Separa palavras coladas em CamelCase (ex: WikicatEatingDisorders -> Wikicat Eating Disorders)
    nome_limpo = re.sub(r'([a-z])([A-Z])', r'\1 \2', nome_sem_underline)
    return nome_limpo.strip()


def testar_endpoint_isolado():
    print("--- INICIANDO TESTE DE SANIDADE DO ENDPOINT ---")
    endpoint_url = "https://dbpedia.org/sparql"
    uri_teste = "http://dbpedia.org/resource/Academy_Award"
    
    query = f"""
        PREFIX dbo: <http://dbpedia.org/ontology/>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        
        SELECT ?uri ?label ?abstract WHERE {{
          VALUES ?uri {{ <{uri_teste}> }}
          OPTIONAL {{ ?uri rdfs:label ?label . FILTER(lang(?label) = 'en') }}
          OPTIONAL {{
            {{ ?uri dbo:abstract ?abstract . FILTER(lang(?abstract) = 'en') }}
            UNION
            {{ ?uri rdfs:comment ?abstract . FILTER(lang(?abstract) = 'en') }}
          }}
        }}
    """
    
    try:
        resposta = requests.post(
            endpoint_url,
            data={"query": query, "format": "application/sparql-results+json"},
            headers={
                "User-Agent": "EntityRescuer-Test/1.1",
                "Accept": "application/sparql-results+json",
            },
            timeout=20,
        )
        
        dados = resposta.json()
        resultados = dados.get("results", {}).get("bindings", [])
        
        for row in resultados:
            # 1. Tenta pegar o nome. Se vier vazio, recorta a URI.
            nome = row.get("label", {}).get("value")
            if not nome:
                nome = extrair_nome_da_uri(uri_teste)
                
            # 2. Tenta pegar o abstract. Se vier vazio, repete o nome recortado.
            abstract = row.get("abstract", {}).get("value")
            if abstract:
                sentencas = re.split(r"(?<=[.!?])\s+", abstract)
                desc_final = " ".join(sentencas[:2]) if len(sentencas) > 2 else abstract
            else:
                desc_final = nome
                
            print(f"URI: {uri_teste}")
            print(f"Nome consolidado: {nome}")
            print(f"Descrição consolidada: {desc_final}")
            print("--- TESTE CONCLUÍDO COM SUCESSO ---\n")
            return
            
    except Exception as e:
        print(f"--- FALHA NO TESTE DO ENDPOINT: {e} ---\n")


def resgatar_entidades_qald9(arquivo_relatorio, arquivo_patch_saida):
    testar_endpoint_isolado()

    print(f"Lendo relatório de falhas em: {arquivo_relatorio}")

    if not os.path.exists(arquivo_relatorio) or os.path.getsize(arquivo_relatorio) == 0:
        print("Erro: O arquivo não existe ou está vazio.")
        return

    try:
        with open(arquivo_relatorio, "r", encoding="utf-8") as f:
            relatorio = json.load(f)
    except json.JSONDecodeError as e:
        print(f"Erro ao ler o JSON do relatório: {e}")
        return

    todas_falhas = relatorio.get("falhas_para_resgatar", [])
    uris_para_resgatar = set()

    for falha in todas_falhas:
        uri = falha.get("uri", "")
        if not uri:
            continue

        if uri.startswith("dbr:"):
            uri_completa = uri.replace("dbr:", "http://dbpedia.org/resource/")
        elif uri.startswith("dbo:"):
            uri_completa = uri.replace("dbo:", "http://dbpedia.org/ontology/")
        else:
            uri_completa = uri

        uris_para_resgatar.add(uri_completa)

    print(f"Total de URIs únicas a resgatar via SPARQL: {len(uris_para_resgatar)}")

    if not uris_para_resgatar:
        print("Nenhuma URI para resgatar.")
        return

    entidades_resgatadas = {}
    uris_lista = list(uris_para_resgatar)
    tamanho_lote = 10 
    total_lotes = (len(uris_lista) // tamanho_lote) + 1
    endpoint_url = "https://dbpedia.org/sparql"

    for i in range(0, len(uris_lista), tamanho_lote):
        lote = uris_lista[i : i + tamanho_lote]
        valores_sparql = " ".join([f"<{uri}>" for uri in lote])

        query = f"""
            PREFIX dbo: <http://dbpedia.org/ontology/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            
            SELECT ?uri ?label ?abstract WHERE {{
              VALUES ?uri {{ {valores_sparql} }}
              OPTIONAL {{ ?uri rdfs:label ?label . FILTER(lang(?label) = 'en') }}
              OPTIONAL {{
                {{ ?uri dbo:abstract ?abstract . FILTER(lang(?abstract) = 'en') }}
                UNION
                {{ ?uri rdfs:comment ?abstract . FILTER(lang(?abstract) = 'en') }}
              }}
            }}
            """

        num_lote = (i // tamanho_lote) + 1
        print(f"Buscando lote {num_lote} de {total_lotes} ({len(lote)} URIs)...")

        sucesso_lote = False
        for tentativa in range(3):
            try:
                resposta = requests.post(
                    endpoint_url,
                    data={"query": query, "format": "application/sparql-results+json"},
                    headers={
                        "User-Agent": "EntityRescuer-QALD9/1.1",
                        "Accept": "application/sparql-results+json",
                    },
                    timeout=45,
                )

                if resposta.status_code != 200:
                    print(f"  [Aviso] Endpoint retornou erro {resposta.status_code}. Tentativa {tentativa + 1}/3.")
                    time.sleep(3)
                    continue

                dados = resposta.json()
                resultados = dados.get("results", {}).get("bindings", [])

                for row in resultados:
                    uri_retornada = row.get("uri", {}).get("value")
                    
                    # 1. Fallback do Nome usando a URI
                    nome = row.get("label", {}).get("value")
                    if not nome:
                        nome = extrair_nome_da_uri(uri_retornada)

                    # 2. Fallback do Abstract copiando o Nome gerado
                    abstract = row.get("abstract", {}).get("value")
                    if abstract:
                        sentencas = re.split(r"(?<=[.!?])\s+", abstract)
                        desc_final = " ".join(sentencas[:2]) if len(sentencas) > 2 else abstract
                    else:
                        desc_final = nome

                    # Restaura a chave para o formato original (com dbr:)
                    chave_id = uri_retornada.replace("http://dbpedia.org/resource/", "dbr:")
                    entidades_resgatadas[chave_id] = {"name": nome, "description": desc_final}

                sucesso_lote = True
                break

            except Exception as e:
                print(f"  [Erro] Falha na conexão (Tentativa {tentativa + 1}/3): {e}")
                time.sleep(4)

        if not sucesso_lote:
            print(f"  [Falha] O lote {num_lote} esgotou as tentativas e foi pulado.")

        time.sleep(2)

    with open(arquivo_patch_saida, "w", encoding="utf-8") as f:
        json.dump(entidades_resgatadas, f, indent=2, ensure_ascii=False)

    print(f"\nResgate concluído! {len(entidades_resgatadas)} URIs salvas em {arquivo_patch_saida}")

# Exemplo de uso
resgatar_entidades_qald9('relatorio_hdt_qald9_unificado.json', 'entidades_patch_qald9_unificado.json')