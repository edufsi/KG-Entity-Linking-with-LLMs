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
    
    dict_entidades = {}
    dict_relacoes = {}
    
    # ---------------------------------------------------------
    # DICIONÁRIO UNIVERSAL DE PREFIXOS
    # ---------------------------------------------------------
    PREFIXOS = {
        "http://dbpedia.org/resource/Category:": "dbc:",
        "http://dbpedia.org/resource/": "dbr:",
        "http://dbpedia.org/ontology/": "dbo:",
        "http://dbpedia.org/property/": "dbp:",
        "http://dbpedia.org/class/yago/": "yago:",
        "http://xmlns.com/foaf/0.1/": "foaf:",
        "http://www.w3.org/2002/07/owl#": "owl:",
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#": "rdf:",
        "http://www.w3.org/2000/01/rdf-schema#": "rdfs:",
        "http://purl.org/dc/terms/": "dct:",
        "http://www.w3.org/2004/02/skos/core#": "skos:"
    }

    def formatar_uri_e_nome(uri_bruta, nome_fallback=""):
        """Traduz URIs longas para prefixos curtos e extrai o nome limpo lidando com '#' e '/'."""
        uri_fmt = uri_bruta
        for url_extensa, prefixo in PREFIXOS.items():
            if uri_bruta.startswith(url_extensa):
                uri_fmt = uri_bruta.replace(url_extensa, prefixo)
                break
                
        # Se for um namespace alienígena, encapsulamos entre <>
        if uri_fmt == uri_bruta:
            uri_fmt = f"<{uri_bruta}>"
            
        if nome_fallback:
            nome_limpo = nome_fallback
        else:
            base = uri_bruta.split('#')[-1] if '#' in uri_bruta else uri_bruta.split('/')[-1]
            base = base.replace("Category:", "") # Prevenção extra
            nome_limpo = re.sub(r'([a-z])([A-Z])', r'\1 \2', base).replace('_', ' ').strip()
            nome_limpo = re.sub(r'\d+$', '', nome_limpo) if "yago" in uri_bruta else nome_limpo
            
        return uri_fmt, nome_limpo

    # =========================================================
    # 1. CLASSES DA ONTOLOGIA (Generalizado)
    # =========================================================
    _log("Buscando Classes da Ontologia (Geral)...", "INFO")
    # Removemos o filtro estrito do dbo:. Agora pegamos todas as classes!
    query_classes = """
        SELECT ?uri ?label ?comment WHERE {
            ?uri a <http://www.w3.org/2002/07/owl#Class> .
            ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
            FILTER (lang(?label) = 'en')
            OPTIONAL { ?uri <http://www.w3.org/2000/01/rdf-schema#comment> ?comment . FILTER(lang(?comment) = 'en') }
        }
    """
    for row in _query_sparql(source, query_classes):
        uri_bruta = row['uri']['value']
        label = row['label']['value']
        uri_fmt, _ = formatar_uri_e_nome(uri_bruta)
        
        desc_bruta = row['comment']['value'] if 'comment' in row else ""
        dict_entidades[uri_fmt] = {
            "name": label,
            "description": _extrair_sentencas(desc_bruta, 2, max_chars)
        }
            
    # =========================================================
    # 1.5. PROPRIEDADES E RELAÇÕES (Generalizado: unificando dbo, dbp, foaf, etc)
    # =========================================================
    _log("Buscando Propriedades e Relações (Geral)...", "INFO")
    # Uma única query poderosa para capturar propriedades de qualquer namespace
    query_props = """
        SELECT DISTINCT ?uri ?label ?comment WHERE {
            ?uri a ?type .
            FILTER (?type IN (<http://www.w3.org/1999/02/22-rdf-syntax-ns#Property>, <http://www.w3.org/2002/07/owl#ObjectProperty>, <http://www.w3.org/2002/07/owl#DatatypeProperty>))
            ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
            FILTER (lang(?label) = 'en')
            OPTIONAL { ?uri <http://www.w3.org/2000/01/rdf-schema#comment> ?comment . FILTER(lang(?comment) = 'en') }
        }
    """
    for row in _query_sparql(source, query_props):
        uri_bruta = row['uri']['value']
        label = row['label']['value']
        uri_fmt, _ = formatar_uri_e_nome(uri_bruta)
        
        desc_bruta = row['comment']['value'] if 'comment' in row else ""
        dict_relacoes[uri_fmt] = {
            "name": label,
            "description": _extrair_sentencas(desc_bruta, 1, max_chars)
        }

    # =========================================================
    # 2. CLASSES YAGO E CATEGORIAS (Paginação Keyset)
    # =========================================================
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
            uri_fmt, nome_limpo = formatar_uri_e_nome(uri_bruta)
            
            if uri_fmt not in dict_entidades:
                dict_entidades[uri_fmt] = {
                    "name": nome_limpo,
                    "description": f"[Yago Class] Yago taxonomy class representing {nome_limpo}."
                }
        ultima_uri = list(resultados)[-1]['uri']['value']

    _log("Buscando Categorias (dbc:) via paginação...", "INFO")
    ultima_uri = ""
    while True:
        filtro_cursor = f"FILTER (?uri > <{ultima_uri}>)" if ultima_uri else ""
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
            uri_fmt, nome_limpo = formatar_uri_e_nome(uri_bruta)
            
            if uri_fmt not in dict_entidades:
                dict_entidades[uri_fmt] = {
                    "name": nome_limpo,
                    "description": f"[Category] DBpedia structural category for {nome_limpo}."
                }
        ultima_uri = list(resultados)[-1]['uri']['value']

    # =========================================================
    # 3. RECURSOS GLOBAIS VIA KEYSET PAGINATION
    # =========================================================
    _log("Buscando Recursos Gerais (Com e Sem Abstract) via paginação...", "INFO")
    limit_rec = 10000  
    ultima_uri = ""
    total_recursos = 0
    
    while True:
        _log(f"Baixando lote após URI -> '...{ultima_uri[-30:] if ultima_uri else 'INÍCIO'}' | Acumulado res: {total_recursos}", "INFO")
        
        filtro_cursor = f"FILTER (?uri > <{ultima_uri}>)" if ultima_uri else ""
        
        # Query ultra-permissiva: busca QUALQUER entidade que possua um label em inglês
        query_recursos = f"""
            SELECT ?uri ?label ?abstract WHERE {{
                {{
                    SELECT DISTINCT ?uri ?label WHERE {{
                        ?uri <http://www.w3.org/2000/01/rdf-schema#label> ?label .
                        FILTER (lang(?label) = 'en')
                        {filtro_cursor}
                    }}
                    ORDER BY ?uri
                    LIMIT {limit_rec}
                }}
                OPTIONAL {{ 
                    ?uri <http://dbpedia.org/ontology/abstract> ?abstract . 
                    FILTER (lang(?abstract) = 'en') 
                }}
            }}
        """
        resultados = _query_sparql(source, query_recursos)
        if not resultados:
            _log("🏁 Fim absoluto dos recursos alcançado!", "SUCESSO")
            break
            
        for row in list(resultados):
            uri_bruta = row['uri']['value']
            label = row['label']['value']
            
            # Passamos o label diretamente para poupar processamento de split()
            uri_fmt, _ = formatar_uri_e_nome(uri_bruta, nome_fallback=label)
            
            # Prevenção: Se for uma propriedade que já processamos, pulamos para não poluir as entidades
            if uri_fmt in dict_relacoes:
                continue
                
            texto_abstract = row['abstract']['value'] if 'abstract' in row else ""
            
            # Salvamos a entidade (Sobrescrevendo apenas se tiver um abstract para adicionar)
            if uri_fmt not in dict_entidades or texto_abstract:
                dict_entidades[uri_fmt] = {
                    "name": label,
                    "description": _extrair_sentencas(texto_abstract, 1, max_chars)
                }
                
            total_recursos += 1
            
        ultima_uri = list(resultados)[-1]['uri']['value']
        
        if total_recursos % 100000 == 0:
            _log(f"Progresso: {total_recursos} recursos sequenciais salvos na RAM...", "INFO")
            with open(f"{output_prefix}_entities.json.tmp", 'w', encoding='utf-8') as f:
                json.dump(dict_entidades, f, ensure_ascii=False)

    # =========================================================
    # 4. AUDITORIA, ENRIQUECIMENTO E LIMPEZA FINAL
    # =========================================================
    _log("Realizando auditoria de qualidade nos dois universos...", "INFO")
    
    entidades_finais = {}
    for uri, dados in dict_entidades.items():
        label = dados.get("name", "").strip()
        descricao = dados.get("description", "").strip()
        
        # Fallback Universal para entidades órfãs/sem texto
        if not descricao or len(descricao) <= 3 or descricao.lower() == label.lower():
            if uri.startswith("dbo:") or uri.startswith("owl:") or uri.startswith("rdf:"):
                descricao = f"[Ontology Concept] Structural concept representing {label}."
            elif uri.startswith("yago:"):
                descricao = f"[Yago Class] Yago taxonomy class representing {label}."
            elif uri.startswith("dbc:"):
                descricao = f"[Category] DBpedia structural category for {label}."
            else:
                descricao = f"[Entity] Knowledge graph resource representing {label}."
                
        entidades_finais[uri] = { "name": label, "description": descricao }

    relacoes_finais = {}
    for uri, dados in dict_relacoes.items():
        label = dados.get("name", "").strip()
        descricao = dados.get("description", "").strip()
        
        # Fallback Universal para relações órfãs/sem texto
        if not descricao or len(descricao) <= 3:
            descricao = f"[Property] Knowledge graph property representing {label}."
            
        if label:
            relacoes_finais[uri] = { "name": label, "description": descricao }

    # Salvamento Final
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