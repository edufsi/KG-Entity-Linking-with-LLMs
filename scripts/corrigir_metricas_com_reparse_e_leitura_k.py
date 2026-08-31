import json
import os
import re

# ==========================================
# 0. FUNÇÃO PARA EXTRAIR K DO CAMINHO
# ==========================================
def extrair_k_do_caminho(caminho):
    """
    Procura por padrões como '_k_50', '_k_25_25', '_k_10_20' no caminho.
    Retorna a soma dos valores numéricos encontrados logo após '_k_'.
    """
    match = re.search(r"_k_(\d+(?:_\d+)*)", caminho)
    if match:
        numeros = match.group(1).split('_')
        soma_k = sum(int(num) for num in numeros)
        print(f"⚙️ Parâmetro K detectado no caminho: {match.group(0)} -> K Total = {soma_k}")
        return soma_k
    
    print("⚠️ Parâmetro K não detectado no caminho. Usando fallback padrão: K=50")
    return 50


# ==========================================
# 1. PARSER DE SPARQL E URIS (GABARITO)
# ==========================================

DBPEDIA_URI_PATTERN = re.compile(
    r"(http://dbpedia\.org/(?:resource/Category:|resource|ontology|property|class/yago)/[a-zA-Z0-9_\-\(\)\.\,'\+%:]+)"
)

def normalizar_uri(uri):
    if not uri: return ""
    uri = str(uri).strip().strip("<>")
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://dbpedia.org/class/yago/", "yago:")
    
    if uri.startswith("dbr:Category:"):
        uri = uri.replace("dbr:Category:", "dbc:") 
        
    uri = uri.strip()

    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:"]:
        return ""
        
    return uri

def eh_entidade(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("yago:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper()
    )

def eh_relacao(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbp:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()
    )

def extrair_uris_dbpedia(texto):
    if not texto: return []
    encontradas = DBPEDIA_URI_PATTERN.findall(texto)
    uris_normalizadas = [normalizar_uri(uri) for uri in encontradas]
    return list(dict.fromkeys(u for u in uris_normalizadas if u))

def extrair_uris_do_sparql(sparql):
    if not sparql: return []
    prefix_pattern = re.compile(r"PREFIX\s+([a-zA-Z0-9_\-]+)\s*:\s*<([^>]+)>", re.IGNORECASE)
    prefix_dict = {}
    for match in prefix_pattern.finditer(sparql):
        prefix_dict[match.group(1)] = match.group(2)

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

    termo_prefixado_pattern = re.compile(r"(?<!PREFIX )([a-zA-Z0-9_\-]+):([a-zA-Z0-9_\-\(\)\.\,'\+%:]+)")
    sparql_expandido = sparql
    for match in termo_prefixado_pattern.finditer(sparql):
        prefixo = match.group(1)
        termo = match.group(2)
        if prefixo in prefix_dict:
            url_completa = f"<{prefix_dict[prefixo]}{termo}>"
            string_original = f"{prefixo}:{termo}"
            sparql_expandido = sparql_expandido.replace(string_original, url_completa)

    return extrair_uris_dbpedia(sparql_expandido)

def mapear_gabarito_qald9(caminho_dataset_original):
    """Lê o QALD-9 original e cria um mapa {pergunta: [uris_corretas]}"""
    with open(caminho_dataset_original, "r", encoding="utf-8") as f:
        dados_originais = json.load(f)

    questoes = dados_originais.get("questions", dados_originais if isinstance(dados_originais, list) else [])
    mapa_gabarito = {}

    for item in questoes:
        pergunta_en = ""
        for q in item.get("question", []):
            if q.get("language") == "en":
                pergunta_en = q.get("string", "").strip()
                break
        if not pergunta_en and item.get("question"):
            pergunta_en = item["question"][0].get("string", "").strip()

        query_obj = item.get("query", {})
        sparql_str = query_obj.get("sparql", "") if isinstance(query_obj, dict) else str(query_obj)
        
        uris_cruas = extrair_uris_do_sparql(sparql_str)
        mapa_gabarito[pergunta_en] = [normalizar_uri(u) for u in uris_cruas if normalizar_uri(u)]

    return mapa_gabarito

# ==========================================
# 2. FUNÇÕES MATEMÁTICAS
# ==========================================

def calcular_metricas(preditas, esperadas):
    set_pred = set(preditas)
    set_esp = set(esperadas)
    
    if not set_esp or not set_pred: 
        return 0.0, 0.0, 0.0

    intersecao = set_pred.intersection(set_esp)
    precision = len(intersecao) / len(set_pred)
    recall = len(intersecao) / len(set_esp)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

def mencao_compativel(predita, esperada):
    if not predita or not esperada: return False
    return predita == esperada or predita in esperada or esperada in predita

def calcular_proxy(preditas, esperadas):
    if not preditas or not esperadas: 
        return 0.0, 0.0, 0.0
    
    preditas_corretas = sum(1 for p in preditas if any(mencao_compativel(p, e) for e in esperadas))
    esperadas_cobertas = sum(1 for e in esperadas if any(mencao_compativel(p, e) for p in preditas))
    
    precision = preditas_corretas / len(preditas)
    recall = esperadas_cobertas / len(esperadas)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

# ==========================================
# 3. ROTINA DE REPARO
# ==========================================

def reavaliar_log(caminho_json, caminho_qald9_original, k_max_por_entidade):
    print(f"📖 Lendo Gabarito: {caminho_qald9_original}")
    gabarito = mapear_gabarito_qald9(caminho_qald9_original)

    print(f"📖 Lendo Log para Corrigir: {caminho_json}")
    with open(caminho_json, 'r', encoding='utf-8') as f:
        dados = json.load(f)

    questoes = dados.get("detalhamento_por_pergunta", [])
    total = len(questoes)
    if total == 0:
        print("❌ Nenhuma questão encontrada para avaliar.")
        return

    somas = {
        "geral": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "proxy_ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "proxy_rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
    }
    
    # K é construído dinamicamente!
    valores_k_teste = list(range(1, k_max_por_entidade + 1))
    somas_k = {k: {"p": 0.0, "r": 0.0, "h": 0.0} for k in valores_k_teste}

    for idx, item in enumerate(questoes):
        pergunta = item.get("pergunta", "")
        
        # O PULO DO GATO: Sobrescrever a URI esperada com a extraída corretamente agora
        if pergunta in gabarito:
            uris_esp = gabarito[pergunta]
            item["uris_esperadas"] = uris_esp
        else:
            uris_esp = [normalizar_uri(u) for u in item.get("uris_esperadas", [])]

        uris_pred = [normalizar_uri(u) for u in item.get("uris_preditas", [])]

        esp_ent = [u for u in uris_esp if eh_entidade(u)]
        esp_rel = [u for u in uris_esp if eh_relacao(u)]
        pred_ent = [u for u in uris_pred if eh_entidade(u)]
        pred_rel = [u for u in uris_pred if eh_relacao(u)]

        pg, rg, f1g = calcular_metricas(uris_pred, uris_esp)
        pe, re, f1e = calcular_metricas(pred_ent, esp_ent)
        pr, rr, f1r = calcular_metricas(pred_rel, esp_rel)

        somas["geral"]["p"] += pg; somas["geral"]["r"] += rg; somas["geral"]["f1"] += f1g
        somas["ent"]["p"] += pe; somas["ent"]["r"] += re; somas["ent"]["f1"] += f1e
        somas["rel"]["p"] += pr; somas["rel"]["r"] += rr; somas["rel"]["f1"] += f1r

        item["metricas"]["geral"] = {"precision": round(pg, 4), "recall": round(rg, 4), "f1": round(f1g, 4)}
        item["metricas"]["entidades"] = {"precision": round(pe, 4), "recall": round(re, 4), "f1": round(f1e, 4)}
        item["metricas"]["relacoes"] = {"precision": round(pr, 4), "recall": round(rr, 4), "f1": round(f1r, 4)}

        bloco_mencoes = item.get("extracao_mencoes", {})
        
        p_menc_e = bloco_mencoes.get("entidades", {}).get("mencoes_preditas", [])
        e_menc_e = bloco_mencoes.get("entidades", {}).get("mencoes_esperadas_proxy", [])
        px_pe, px_re, px_f1e = calcular_proxy(p_menc_e, e_menc_e)
        
        p_menc_r = bloco_mencoes.get("relacoes", {}).get("mencoes_preditas", [])
        e_menc_r = bloco_mencoes.get("relacoes", {}).get("mencoes_esperadas_proxy", [])
        px_pr, px_rr, px_f1r = calcular_proxy(p_menc_r, e_menc_r)

        somas["proxy_ent"]["p"] += px_pe; somas["proxy_ent"]["r"] += px_re; somas["proxy_ent"]["f1"] += px_f1e
        somas["proxy_rel"]["p"] += px_pr; somas["proxy_rel"]["r"] += px_rr; somas["proxy_rel"]["f1"] += px_f1r

        item["metricas"]["extracao_mencoes_proxy"] = {
            "entidades": {"precision": round(px_pe, 4), "recall": round(px_re, 4), "f1": round(px_f1e, 4)},
            "relacoes": {"precision": round(px_pr, 4), "recall": round(px_rr, 4), "f1": round(px_f1r, 4)}
        }

        # 4. Refazer Métricas de Recuperação (@K) APENAS PARA ENTIDADES
        cand_brutos = item.get("candidatos_recuperados", [])
        candidatos_por_entidade = [
            cand_brutos[i : i + k_max_por_entidade] 
            for i in range(0, len(cand_brutos), k_max_por_entidade)
        ]

        metricas_k_locais = {}
        
        # Usar apenas as entidades esperadas!
        set_esp_ent = set(esp_ent)

        for k in valores_k_teste:
            top_k_plano = []
            for sublista in candidatos_por_entidade:
                top_k_plano.extend(sublista[:k])
            
            top_k_plano = list(dict.fromkeys(top_k_plano))
            set_top_k = set(top_k_plano)
            
            intersecao = set_top_k.intersection(set_esp_ent)

            if not set_esp_ent or not top_k_plano: 
                pk = rk = hk = 0.0
            else:
                pk = len(intersecao) / len(top_k_plano)
                rk = len(intersecao) / len(set_esp_ent)
                hk = 1.0 if intersecao else 0.0

            somas_k[k]["p"] += pk; somas_k[k]["r"] += rk; somas_k[k]["h"] += hk
            
            metricas_k_locais[f"@{k}"] = {
                "precision": round(pk, 4), 
                "recall": round(rk, 4), 
                "hit": hk,
                "acertos": len(intersecao), 
                "total_candidatos_avaliados": len(top_k_plano),
                "total_esperadas": len(set_esp_ent)
            }
        
        item["metricas"]["recuperacao_candidatos"] = metricas_k_locais

    # 5. Atualizar Bloco MACRO
    dados["resultados_finais_MACRO"] = {
        "geral": {
            "precision": round(somas["geral"]["p"] / total, 4),
            "recall": round(somas["geral"]["r"] / total, 4),
            "f1_score": round(somas["geral"]["f1"] / total, 4)
        },
        "entidades": {
            "precision": round(somas["ent"]["p"] / total, 4),
            "recall": round(somas["ent"]["r"] / total, 4),
            "f1_score": round(somas["ent"]["f1"] / total, 4)
        },
        "relacoes": {
            "precision": round(somas["rel"]["p"] / total, 4),
            "recall": round(somas["rel"]["r"] / total, 4),
            "f1_score": round(somas["rel"]["f1"] / total, 4)
        },
        "extracao_mencoes_proxy": {
            "entidades": {
                "precision": round(somas["proxy_ent"]["p"] / total, 4),
                "recall": round(somas["proxy_ent"]["r"] / total, 4),
                "f1_score": round(somas["proxy_ent"]["f1"] / total, 4)
            },
            "relacoes": {
                "precision": round(somas["proxy_rel"]["p"] / total, 4),
                "recall": round(somas["proxy_rel"]["r"] / total, 4),
                "f1_score": round(somas["proxy_rel"]["f1"] / total, 4)
            },
            "observacao": "Proxy calculada comparando nomes extraidos pelo LLM com rotulos derivados das URIs esperadas; nao substitui gold standard manual de mencoes/spans."
        },
        "recuperacao_candidatos": {
            f"@{k}": {
                "precision": round(somas_k[k]["p"] / total, 4),
                "recall": round(somas_k[k]["r"] / total, 4),
                "hit_rate": round(somas_k[k]["h"] / total, 4)
            }
            for k in valores_k_teste
        }
    }

    # 6. Sobrescrever o Arquivo
    with open(caminho_json, 'w', encoding='utf-8') as f:
        json.dump(dados, f, indent=4, ensure_ascii=False)
    
    print(f"✅ Sucesso! As URIs foram re-extraídas, K={k_max_por_entidade} mapeado, e o arquivo corrigido.")

# ==========================================
# 3. EXECUÇÃO
# ==========================================
if __name__ == "__main__":
    ARQUIVO_ALVO = "/mnt/e/backup_c/Documents/Github/EntityLinking2/resultados/semantica_nome_e_nome_descricao_k_50_50_qald9/metricas.json" 
    ARQUIVO_ORIGINAL_QALD = "datasets/qald9/qald-9-test-multilingual.json"
    
    if os.path.exists(ARQUIVO_ALVO) and os.path.exists(ARQUIVO_ORIGINAL_QALD):
        # Chama a nova função para inferir K a partir do nome da pasta pai
        k_dinamico = extrair_k_do_caminho(os.path.dirname(ARQUIVO_ALVO))
        
        reavaliar_log(ARQUIVO_ALVO, ARQUIVO_ORIGINAL_QALD, k_max_por_entidade=k_dinamico)
    else:
        print("❌ Arquivo de log ou dataset original não encontrado. Ajuste os caminhos.")