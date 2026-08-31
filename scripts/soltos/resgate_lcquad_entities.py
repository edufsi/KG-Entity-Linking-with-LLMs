import json
import os
import re
import time
import requests
import urllib.parse

def resgatar_entidades_dbpedia_universal(arquivo_relatorio, arquivo_patch_saida):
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

    # Tenta pegar do relatório unificado, senão faz fallback para os relatórios individuais
    todas_falhas = relatorio.get("falhas_para_resgatar", [])
    if not todas_falhas:
        todas_falhas = relatorio.get("falha_extracao (existe no HDT)", []) + \
                       relatorio.get("falha_base (nao existe no HDT)", []) + \
                       relatorio.get("falha_dataset (nao existe no grafo)", [])

    uris_para_resgatar = set()
    mapa_sparql_para_original = {}

    for falha in todas_falhas:
        uri_original = falha.get("uri", "")
        if not uri_original:
            continue

        # 1. Filtro: Ignorar propriedades (prefixos dbp: ou dbo: com inicial minúscula)
        is_property = False
        if uri_original.startswith("dbp:"):
            is_property = True
        elif uri_original.startswith("dbo:") and uri_original[4:5].islower():
            is_property = True
        elif "dbpedia.org/ontology/" in uri_original and uri_original.split("/")[-1][0].islower():
            is_property = True
        elif "dbpedia.org/property/" in uri_original:
            is_property = True

        if is_property:
            continue # Ignora, pois não queremos resgatar propriedades para o índice denso

        # Expande prefixos para a query SPARQL
        if uri_original.startswith("dbr:"):
            uri_full = uri_original.replace("dbr:", "http://dbpedia.org/resource/")
        elif uri_original.startswith("dbo:"):
            uri_full = uri_original.replace("dbo:", "http://dbpedia.org/ontology/")
        else:
            uri_full = uri_original

        # Removemos o 'unquote' total. A URI deve manter os encodings (%) 
        # para não quebrar a sintaxe <URI> do SPARQL com espaços literais.
        uri_sparql = uri_full
        
        uris_para_resgatar.add(uri_sparql)
        mapa_sparql_para_original[uri_sparql] = uri_original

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

        # Query blindada: Usa Property Paths (|, /), SAMPLE e GROUP BY para evitar os bugs do Virtuoso
        query = f"""
        PREFIX dbo: <http://dbpedia.org/ontology/>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        
        SELECT ?uri (SAMPLE(?lbl) AS ?label) (SAMPLE(?abs) AS ?abstract) WHERE {{
          VALUES ?uri {{ {valores_sparql} }}
          OPTIONAL {{ ?uri rdfs:label ?lbl . FILTER(langMatches(lang(?lbl), 'en')) }}
          OPTIONAL {{ 
            ?uri dbo:abstract | rdfs:comment | (dbo:wikiPageRedirects/dbo:abstract) ?abs . 
            FILTER(langMatches(lang(?abs), 'en')) 
          }}
        }} GROUP BY ?uri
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
                        "User-Agent": "EntityRescuer-Universal/2.0",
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
                    if not uri_retornada:
                        continue

                    # Recupera a chave exata como estava no seu arquivo de falhas (ex: dbr:Medical)
                    chave_original = mapa_sparql_para_original.get(uri_retornada, uri_retornada)

                    # Processamento de Nome (com fallback para classes YAGO)
                    lbl_val = row.get("label", {}).get("value")
                    if not lbl_val:
                        nome_bruto = uri_retornada.split("/")[-1].replace("_", " ").split("#")[-1]
                        nome = re.sub(r'([a-z])([A-Z])', r'\1 \2', nome_bruto) # Separa CamelCase
                    else:
                        nome = lbl_val

                    # Processamento de Abstract (com fallback em caso nulo)
                    abs_val = row.get("abstract", {}).get("value")
                    if abs_val:
                        sentencas = re.split(r"(?<=[.!?])\s+", abs_val)
                        desc_final = " ".join(sentencas[:2]) if len(sentencas) > 2 else abs_val
                    else:
                        # Se não tem abstract mesmo seguindo redirects (ex: YAGO), usamos o nome limpo como descrição
                        desc_final = nome

                    entidades_resgatadas[chave_original] = {"name": nome, "description": desc_final}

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
resgatar_entidades_dbpedia_universal('relatorio_sparql_lcquad_unificado.json', 'entidades_patch_lcquad_unificado.json')