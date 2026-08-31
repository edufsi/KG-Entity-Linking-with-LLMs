import json
import os

# ==========================================
# 1. FUNÇÕES AUXILIARES DE AVALIAÇÃO
# ==========================================

def normalizar_uri(uri):
    if not uri: return ""
    uri = str(uri).strip().strip("<>")
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    return uri.strip()

def eh_entidade(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbr:") or uri.startswith("dbc:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper()
    )

def eh_relacao(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbp:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()
    )

def calcular_metricas(preditas, esperadas):
    set_pred = set(preditas)
    set_esp = set(esperadas)
    if not set_esp and not set_pred: return 1.0, 1.0, 1.0
    if not set_esp or not set_pred: return 0.0, 0.0, 0.0

    intersecao = set_pred.intersection(set_esp)
    precision = len(intersecao) / len(set_pred)
    recall = len(intersecao) / len(set_esp)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

def mencao_compativel(predita, esperada):
    if not predita or not esperada: return False
    return predita == esperada or predita in esperada or esperada in predita

def calcular_proxy(preditas, esperadas):
    if not preditas and not esperadas: return 1.0, 1.0, 1.0
    if not preditas or not esperadas: return 0.0, 0.0, 0.0
    
    preditas_corretas = sum(1 for p in preditas if any(mencao_compativel(p, e) for e in esperadas))
    esperadas_cobertas = sum(1 for e in esperadas if any(mencao_compativel(p, e) for p in preditas))
    
    precision = preditas_corretas / len(preditas)
    recall = esperadas_cobertas / len(esperadas)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

# ==========================================
# 2. FUNÇÃO PRINCIPAL DE REPARO
# ==========================================

def reavaliar_log(caminho_json, k_max_por_entidade=50):
    print(f"Lendo arquivo: {caminho_json}")
    with open(caminho_json, 'r', encoding='utf-8') as f:
        dados = json.load(f)

    questoes = dados.get("detalhamento_por_pergunta", [])
    total = len(questoes)
    if total == 0:
        print("Nenhuma questão encontrada para avaliar.")
        return

    # Acumuladores MACRO
    somas = {
        "geral": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "proxy_ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
        "proxy_rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
    }
    
    valores_k_teste = list(range(1, 51))
    somas_k = {k: {"p": 0.0, "r": 0.0, "h": 0.0} for k in valores_k_teste}

    for idx, item in enumerate(questoes):
        # 1. Preparar listas de URIs
        uris_esp = [normalizar_uri(u) for u in item.get("uris_esperadas", [])]
        uris_pred = [normalizar_uri(u) for u in item.get("uris_preditas", [])]

        esp_ent = [u for u in uris_esp if eh_entidade(u)]
        esp_rel = [u for u in uris_esp if eh_relacao(u)]
        pred_ent = [u for u in uris_pred if eh_entidade(u)]
        pred_rel = [u for u in uris_pred if eh_relacao(u)]

        # 2. Refazer Métricas de URIs
        pg, rg, f1g = calcular_metricas(uris_pred, uris_esp)
        pe, re, f1e = calcular_metricas(pred_ent, esp_ent)
        pr, rr, f1r = calcular_metricas(pred_rel, esp_rel)

        somas["geral"]["p"] += pg; somas["geral"]["r"] += rg; somas["geral"]["f1"] += f1g
        somas["ent"]["p"] += pe; somas["ent"]["r"] += re; somas["ent"]["f1"] += f1e
        somas["rel"]["p"] += pr; somas["rel"]["r"] += rr; somas["rel"]["f1"] += f1r

        # Atualizar no JSON da questão
        item["metricas"]["geral"] = {"precision": round(pg, 4), "recall": round(rg, 4), "f1": round(f1g, 4)}
        item["metricas"]["entidades"] = {"precision": round(pe, 4), "recall": round(re, 4), "f1": round(f1e, 4)}
        item["metricas"]["relacoes"] = {"precision": round(pr, 4), "recall": round(rr, 4), "f1": round(f1r, 4)}

        # 3. Refazer Métricas de Proxy (Menções)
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
        
        # O PULO DO GATO 2: Usar apenas as entidades esperadas!
        set_esp_ent = set(esp_ent)

        for k in valores_k_teste:
            top_k_plano = []
            for sublista in candidatos_por_entidade:
                top_k_plano.extend(sublista[:k])
            
            top_k_plano = list(dict.fromkeys(top_k_plano))
            set_top_k = set(top_k_plano)
            
            # Interseção apenas com entidades
            intersecao = set_top_k.intersection(set_esp_ent)

            # Nova regra anti "True Negatives" (nada de nota 1.0 de graça)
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
                "total_esperadas": len(set_esp_ent) # Atualizado aqui para refletir apenas entidades
            }
        
        item["metricas"]["recuperacao_candidatos"] = metricas_k_locais

    # 5. Atualizar Bloco MACRO com as médias corrigidas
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
    
    print(f"Sucesso! Arquivo corrigido.")

# ==========================================
# 3. EXECUÇÃO
# ==========================================
if __name__ == "__main__":
    # Coloque aqui o caminho para o seu JSON que precisa de correção
    ARQUIVO_ALVO = "/mnt/e/backup_c/Documents/Github/EntityLinking2/resultados/semantica_sem_descricao_primeira_etapa_k_50/metricas.json" 


    

    if os.path.exists(ARQUIVO_ALVO):
        reavaliar_log(ARQUIVO_ALVO, k_max_por_entidade=50)
    else:
        print("Arquivo não encontrado. Ajuste a variável ARQUIVO_ALVO.")