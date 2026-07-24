import json
import urllib.parse
import urllib.request
import urllib.error
import nltk
import time
import os
import re
from nltk.tokenize import sent_tokenize
from datetime import datetime

def _log(mensagem, nivel="INFO"):
    timestamp = datetime.now().strftime("%H:%M:%S")
    icones = {"INFO": "ℹ️", "AVISO": "⚠️", "ERRO": "❌", "SUCESSO": "✅", "TIMER": "⏱️"}
    print(f"[{timestamp}] {icones.get(nivel, '')} {mensagem}", flush=True)

def _query_sparql(endpoint_url, query, tentativas=3, timeout_segundos=180):
    params = urllib.parse.urlencode({'query': query, 'format': 'application/json'}).encode('utf-8')
    req = urllib.request.Request(endpoint_url, data=params, headers={
        'Accept': 'application/json',
        'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': 'KGQA-Extractor-DoubleIndex/1.0'
    })
    
    for tentativa in range(1, tentativas + 1):
        inicio = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout_segundos) as response:
                tempo_gasto = round(time.time() - inicio, 2)
                res = json.loads(response.read().decode('utf-8'))
                bindings = res.get('results', {}).get('bindings', [])
                _log(f"Lote recebido em {tempo_gasto}s ({len(bindings)} linhas)", "TIMER")
                return bindings
        except urllib.error.URLError as e:
            tempo_gasto = round(time.time() - inicio, 2)
            if "104" in str(e) or "reset by peer" in str(e).lower():
                _log(f"[Tentativa {tentativa}/{tentativas}] Virtuoso redefiniu conexão (Possível Checkpoint). Aguardando...", "AVISO")
            else:
                _log(f"[Tentativa {tentativa}/{tentativas}] Falha de conexão após {tempo_gasto}s: {e.reason}", "AVISO")
        except Exception as e:
            tempo_gasto = round(time.time() - inicio, 2)
            _log(f"[Tentativa {tentativa}/{tentativas}] Erro inesperado após {tempo_gasto}s: {e}", "AVISO")
            
        if tentativa < tentativas:
            time.sleep(5 * tentativa)
            
    _log("❌ Falha definitiva ao consultar o Virtuoso após retentativas.", "ERRO")
    return []

def _extrair_sentencas(texto_abstract, max_sentencas=1, limite_seguranca_chars=500):
    if not texto_abstract: return ""
    try:
        sentencas = sent_tokenize(texto_abstract)
    except LookupError:
        try:
            nltk.download('punkt')
            nltk.download('punkt_tab', quiet=True)
        except: pass
        sentencas = sent_tokenize(texto_abstract)
        
    texto_final = " ".join(sentencas[:max_sentencas])
    if len(texto_final) > limite_seguranca_chars:
        texto_final = texto_final[:limite_seguranca_chars].rsplit(' ', 1)[0] + "..."
    return texto_final

def construct_dataset(source, output_prefix, max_chars=1000):
    print(f"🌐 [Virtuoso Extractor] Conectando ao endpoint: {source}")
    
    dict_entidades = {}  # Recebe dbr:, dbo:Class, yago: e dbc:
    dict_relacoes = {}   # Recebe dbo:prop e dbp:
    
    # 1. Classes da Ontologia -> VAI PARA ENTIDADES
    _log("Buscando Classes da Ontologia (dbo: Maiúsculo)...", "INFO")
    query_classes = """
        SELECT ?uri ?label ?comment WHERE {
            ?uri a <http://www.w3.org/2002/07/owl#Class> .
            ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
            OPTIONAL { ?uri <http://www.w3.org/2000/01/rdf-schema#comment> ?comment . FILTER(lang(?comment) = 'en') }
            FILTER (lang(?label) = 'en')
            FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/ontology/"))
        }
    """
    for row in _query_sparql(source, query_classes):
        uri = row['uri']['value'].replace("http://dbpedia.org/ontology/", "dbo:")
        if uri.replace("dbo:", "")[0].isupper():
            desc_bruta = row['comment']['value'] if 'comment' in row else ""
            dict_entidades[uri] = {
                "name": row['label']['value'],
                "description": _extrair_sentencas(desc_bruta, 2, max_chars) if desc_bruta else ""
            }
            
    # 1.5. Propriedades e Relações (dbo: e dbp:)
    _log("Buscando Propriedades e Relações da Ontologia (dbo: minúsculo)...", "INFO")
    query_props_dbo = """
        SELECT DISTINCT ?uri ?label ?comment
        WHERE {
            ?uri a ?type .
            FILTER (?type IN (<http://www.w3.org/1999/02/22-rdf-syntax-ns#Property>, <http://www.w3.org/2002/07/owl#ObjectProperty>, <http://www.w3.org/2002/07/owl#DatatypeProperty>))
            FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/ontology/"))
            ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
            FILTER (lang(?label) = 'en')
            OPTIONAL { ?uri <http://www.w3.org/2000/01/rdf-schema#comment> ?comment . FILTER(lang(?comment) = 'en') }
        }
    """
    for row in _query_sparql(source, query_props_dbo):
        uri = row['uri']['value'].replace("http://dbpedia.org/ontology/", "dbo:")
        if not uri.replace("dbo:", "")[0].isupper():
            desc = row['comment']['value'] if 'comment' in row else "DBpedia ontology property."
            dict_relacoes[uri] = {
                "name": row['label']['value'],
                "description": _extrair_sentencas(desc, 1, max_chars)
            }

    _log("Buscando Propriedades e Relações dos Infoboxes (dbp:)...", "INFO")
    query_props_dbp = """
        SELECT DISTINCT ?uri ?label ?comment
        WHERE {
            ?uri a ?type .
            FILTER (?type IN (<http://www.w3.org/1999/02/22-rdf-syntax-ns#Property>, <http://www.w3.org/2002/07/owl#ObjectProperty>, <http://www.w3.org/2002/07/owl#DatatypeProperty>))
            FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/property/"))
            ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
            FILTER (lang(?label) = 'en')
            OPTIONAL { ?uri <http://www.w3.org/2000/01/rdf-schema#comment> ?comment . FILTER(lang(?comment) = 'en') }
        }
    """
    for row in _query_sparql(source, query_props_dbp):
        uri = row['uri']['value'].replace("http://dbpedia.org/property/", "dbp:")
        desc = row['comment']['value'] if 'comment' in row else "DBpedia infobox property."
        dict_relacoes[uri] = {
            "name": row['label']['value'],
            "description": _extrair_sentencas(desc, 1, max_chars)
        }

    # 2. Classes Yago e Categorias (Com Paginação Keyset)
    limit_aux = 10000
    
    _log("Buscando Classes Yago (yago:) via paginação...", "INFO")
    ultima_uri = ""
    while True:
        filtro_cursor = f"FILTER (?uri > <{ultima_uri}>)" if ultima_uri else ""
        query_yago = f"""
            SELECT DISTINCT ?uri WHERE {{
                ?s a ?uri .
                FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/class/yago/"))
                {filtro_cursor}
            }}
            ORDER BY ?uri
            LIMIT {limit_aux}
        """
        resultados = _query_sparql(source, query_yago)
        if not resultados: break
        
        for row in list(resultados):
            uri_bruta = row['uri']['value']
            uri = uri_bruta.replace("http://dbpedia.org/class/yago/", "yago:")
            
            # Limpeza do Yago (Ex: Guitarist110151870 -> Guitarist)
            nome_bruto = uri.replace("yago:", "")
            nome_limpo = re.sub(r'\d+$', '', nome_bruto) 
            nome_limpo = re.sub(r'([a-z])([A-Z])', r'\1 \2', nome_limpo).strip()
            
            dict_entidades[uri] = {
                "name": nome_limpo,
                "description": f"[Yago Class] Yago taxonomy class representing {nome_limpo}."
            }
        ultima_uri = list(resultados)[-1]['uri']['value']

    _log("Buscando Categorias (dbc:) via paginação...", "INFO")
    ultima_uri = ""
    while True:
        filtro_cursor = f"FILTER (?uri > <{ultima_uri}>)" if ultima_uri else ""
        # Utilizamos dcterms:subject que é o padrão de ligação da DBpedia para categorias
        query_cat = f"""
            SELECT DISTINCT ?uri WHERE {{
                ?s <http://purl.org/dc/terms/subject> ?uri .
                FILTER (STRSTARTS(STR(?uri), "http://dbpedia.org/resource/Category:"))
                {filtro_cursor}
            }}
            ORDER BY ?uri
            LIMIT {limit_aux}
        """
        resultados = _query_sparql(source, query_cat)
        if not resultados: break
        
        for row in list(resultados):
            uri_bruta = row['uri']['value']
            uri = uri_bruta.replace("http://dbpedia.org/resource/Category:", "dbc:")
            nome_limpo = uri.replace("dbc:", "").replace("_", " ")
            
            dict_entidades[uri] = {
                "name": nome_limpo,
                "description": f"[Category] DBpedia structural category for {nome_limpo}."
            }
        ultima_uri = list(resultados)[-1]['uri']['value']

    # 3. Recursos (dbr:) via Keyset Pagination
    _log("Buscando Recursos (dbr:) com ordenação alfabética isolada em Subquery...", "INFO")
    limit_rec = 10000  
    ultima_uri = ""
    total_recursos = 0
    
    while True:
        _log(f"Baixando lote após URI -> '...{ultima_uri[-30:] if ultima_uri else 'INÍCIO'}' | Acumulado dbr: {total_recursos}", "INFO")
        
        filtro_cursor = f"FILTER (?uri > <{ultima_uri}>)" if ultima_uri else ""
        query_recursos = f"""
            SELECT ?uri ?abstract WHERE {{
                {{
                    SELECT DISTINCT ?uri WHERE {{
                        ?uri <http://dbpedia.org/ontology/abstract> ?dummy_id .
                        {filtro_cursor}
                    }}
                    ORDER BY ?uri
                    LIMIT {limit_rec}
                }}
                ?uri <http://dbpedia.org/ontology/abstract> ?abstract .
                FILTER (lang(?abstract) = 'en')
            }}
        """
        resultados = _query_sparql(source, query_recursos)
        if not resultados:
            _log("🏁 Fim absoluto dos recursos alcançado!", "SUCESSO")
            break
            
        for row in list(resultados):
            uri_bruta = row['uri']['value']
            if not uri_bruta.startswith("http://dbpedia.org/resource/"): continue
                
            uri = uri_bruta.replace("http://dbpedia.org/resource/", "dbr:")
            nome_limpo = uri_bruta.split('/')[-1].replace('_', ' ')
            
            dict_entidades[uri] = {
                "name": nome_limpo,
                "description": _extrair_sentencas(row['abstract']['value'], 1, max_chars)
            }
            total_recursos += 1
            
        ultima_uri = list(resultados)[-1]['uri']['value']
        
        if total_recursos % 100000 == 0:
            _log(f"Progresso: {total_recursos} recursos sequenciais salvos na RAM...", "INFO")
            with open(f"{output_prefix}_entities.json.tmp", 'w', encoding='utf-8') as f:
                json.dump(dict_entidades, f, ensure_ascii=False)

    # 4. Auditoria, Enriquecimento e Limpeza Final
    _log("Realizando auditoria de qualidade nos dois universos...", "INFO")
    
    entidades_finais = {}
    for uri, dados in dict_entidades.items():
        label = dados.get("name", "").strip()
        descricao = dados.get("description", "").strip()
        
        if uri.startswith("dbo:") and (not descricao or len(descricao) <= 15):
            uri_dbr = uri.replace("dbo:", "dbr:")
            if uri_dbr in dict_entidades:
                desc_dbr = dict_entidades[uri_dbr].get("description", "")
                if desc_dbr and len(desc_dbr) > 15:
                    descricao = f"[Ontology Class / Concept] {desc_dbr}"
            if not descricao or len(descricao) <= 15:
                descricao = f"[Ontology Class / Concept] DBpedia structural concept representing {label}."
                
        # O filtro de exclusão foi ajustado para ignorar yago: e dbc: para não removê-los acidentalmente
        if uri.startswith("dbr:") and (not descricao or len(descricao) <= 3 or descricao.lower() == label.lower()):
            continue
            
        entidades_finais[uri] = { "name": label, "description": descricao }

    relacoes_finais = {}
    for uri, dados in dict_relacoes.items():
        label = dados.get("name", "").strip()
        descricao = dados.get("description", "").strip()
        if label:
            relacoes_finais[uri] = { "name": label, "description": descricao }

    caminho_entidades = f"{output_prefix}_entities.json"
    caminho_relacoes = f"{output_prefix}_relations.json"
    
    _log(f"💾 Salvando {len(entidades_finais)} Entidades em: {caminho_entidades}", "SUCESSO")
    with open(caminho_entidades, 'w', encoding='utf-8') as f:
        json.dump(entidades_finais, f, ensure_ascii=False, indent=2)
        
    _log(f"💾 Salvando {len(relacoes_finais)} Relações em: {caminho_relacoes}", "SUCESSO")
    with open(caminho_relacoes, 'w', encoding='utf-8') as f:
        json.dump(relacoes_finais, f, ensure_ascii=False, indent=2)
        
    if os.path.exists(f"{output_prefix}_entities.json.tmp"):
        os.remove(f"{output_prefix}_entities.json.tmp")
        
    _log("🚀 [Virtuoso Extractor] Extração dupla finalizada com sucesso!", "SUCESSO")