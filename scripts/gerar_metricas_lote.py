import json
import glob
import argparse
import os
import importlib
import re
import sys

diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E CATEGORIZAÇÃO
# ==========================================
UNIVERSAL_URI_PATTERN = re.compile(
    r"(http://dbpedia\.org/(?:resource/Category:|resource|ontology|property|class/yago)/[a-zA-Z0-9_\-\(\)\.\,'\+%:]+|http://www\.wikidata\.org/(?:entity|prop(?:/direct|/statement|/qualifier)?)/[QP][0-9]+)"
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
        
    uri = uri.replace("http://www.wikidata.org/prop/direct/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/statement/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/qualifier/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/entity/", "wd:")
        
    uri = uri.strip()
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:", "wd:", "wdt:"]: return ""
    return uri

def eh_entidade(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("yago:") or uri.startswith("wd:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper()
    )

def eh_relacao(uri):
    uri = normalizar_uri(uri)
    return uri.startswith("dbp:") or uri.startswith("wdt:") or uri.startswith("p:") or uri.startswith("ps:") or uri.startswith("pq:") or (
        uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()
    )

def extrair_uris_universal(texto):
    if not texto: return []
    encontradas = UNIVERSAL_URI_PATTERN.findall(texto)
    return list(dict.fromkeys(normalizar_uri(uri) for uri in encontradas if normalizar_uri(uri)))

def extrair_uris_do_sparql(sparql):
    if not sparql: return []
    prefix_pattern = re.compile(r"PREFIX\s+([a-zA-Z0-9_\-]+)\s*:\s*<([^>]+)>", re.IGNORECASE)
    prefix_dict = {}
    for match in prefix_pattern.finditer(sparql):
        prefix_dict[match.group(1)] = match.group(2)

    fallbacks = {
        "res": "http://dbpedia.org/resource/", "dbr": "http://dbpedia.org/resource/",
        "dbo": "http://dbpedia.org/ontology/", "dbp": "http://dbpedia.org/property/",
        "dbc": "http://dbpedia.org/resource/Category:", "yago": "http://dbpedia.org/class/yago/",
        "wd": "http://www.wikidata.org/entity/", "wdt": "http://www.wikidata.org/prop/direct/",
        "p": "http://www.wikidata.org/prop/", "ps": "http://www.wikidata.org/prop/statement/",
        "pq": "http://www.wikidata.org/prop/qualifier/"
    }
    for k, v in fallbacks.items():
        if k not in prefix_dict: prefix_dict[k] = v

    termo_prefixado_pattern = re.compile(r"(?<!PREFIX )([a-zA-Z0-9_\-]+):([a-zA-Z0-9_\-\(\)\.\,'\+%:]+)")
    sparql_expandido = sparql
    for match in termo_prefixado_pattern.finditer(sparql):
        prefixo = match.group(1); termo = match.group(2)
        if prefixo in prefix_dict:
            sparql_expandido = sparql_expandido.replace(f"{prefixo}:{termo}", f"<{prefix_dict[prefixo]}{termo}>")

    return extrair_uris_universal(sparql_expandido)

# ==========================================
# 2. CARREGAMENTO DO GABARITO E K DINÂMICO
# ==========================================
def mapear_gabarito_dataset(caminho_dataset_original, dataset_module=None):
    gabarito = {}
    print(f"Carregando gabarito de: {caminho_dataset_original}")
    if dataset_module:
        adapter = importlib.import_module(dataset_module)
        func_carregar = getattr(adapter, "carregar_dataset_lcquad2", getattr(adapter, "carregar_dataset", None))
        for item in func_carregar(caminho_dataset_original):
            gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item.get("uris_esperadas", []) if u]
        return gabarito

    with open(caminho_dataset_original, "r", encoding="utf-8") as f:
        dados = json.load(f)
        questoes = dados.get("questions", dados if isinstance(dados, list) else [])
        for item in questoes:
            pergunta_en = ""
            for q in item.get("question", []):
                if q.get("language") == "en":
                    pergunta_en = q.get("string", "").strip(); break
            if not pergunta_en and item.get("question"):
                pergunta_en = item["question"][0].get("string", "").strip()
            if not pergunta_en and "question" in item and isinstance(item["question"], str):
                pergunta_en = item["question"]

            query_obj = item.get("query", {})
            sparql_str = item.get("sparql_wikidata", item.get("sparql", "")) if not query_obj else (query_obj.get("sparql", "") if isinstance(query_obj, dict) else str(query_obj))
            gabarito[pergunta_en] = [normalizar_uri(u) for u in extrair_uris_do_sparql(sparql_str) if u]
    return gabarito

def extrair_k_do_caminho(caminho):
    match = re.search(r"_K(\d+(?:_\d+)*)", caminho, re.IGNORECASE)
    if match:
        return sum(int(num) for num in match.group(1).split('_'))
    return 50

# ==========================================
# 3. FUNÇÕES MATEMÁTICAS
# ==========================================
def calcular_metricas(preditas, esperadas):
    set_pred = set(preditas); set_esp = set(esperadas)
    if not set_esp or not set_pred: return 0.0, 0.0, 0.0
    intersecao = set_pred.intersection(set_esp)
    precision = len(intersecao) / len(set_pred)
    recall = len(intersecao) / len(set_esp)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

def mencao_compativel(predita, esperada):
    if not predita or not esperada: return False
    return predita.lower() == esperada.lower()

def calcular_proxy(preditas, esperadas):
    if not preditas or not esperadas: return 0.0, 0.0, 0.0
    preditas_corretas = sum(1 for p in preditas if any(mencao_compativel(p, e) for e in esperadas))
    esperadas_cobertas = sum(1 for e in esperadas if any(mencao_compativel(p, e) for p in preditas))
    precision = preditas_corretas / len(preditas)
    recall = esperadas_cobertas / len(esperadas)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

# ==========================================
# 4. MOTOR DE CONVERSÃO JSONL -> JSON
# ==========================================
def converter_jsonl_para_metricas(arquivos, caminho_dataset_original, dataset_module):
    gabarito = mapear_gabarito_dataset(caminho_dataset_original, dataset_module)

    for arquivo_jsonl in arquivos:
        nome_base = os.path.basename(arquivo_jsonl).replace(".jsonl", "")
        arquivo_saida = os.path.join(os.path.dirname(arquivo_jsonl), f"metricas_{nome_base}.json")
        k_max_por_entidade = extrair_k_do_caminho(nome_base)

        print(f"\nProcessando: {nome_base} (K deduzido: {k_max_por_entidade})")
        
        # 🌟 CONTADORES ISOLADOS
        perguntas_avaliadas_geral = 0
        perguntas_com_entidades = 0
        perguntas_com_relacoes = 0
        total_mencoes_extraidas_llm = 0
        prompt_usado = ""

        somas = {
            "geral": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
        }
        
        valores_k_teste = list(range(1, k_max_por_entidade + 1))
        somas_k = {k: {"p": 0.0, "r": 0.0, "h": 0.0} for k in valores_k_teste}
        dados_saida_detalhamento = []

        with open(arquivo_jsonl, 'r', encoding='utf-8') as f_in:
            for linha in f_in:
                if not linha.strip(): continue
                try: log_dict = json.loads(linha)
                except json.JSONDecodeError: continue
                
                pergunta = log_dict.get("pergunta", "")
                if pergunta not in gabarito or not gabarito[pergunta]: continue
                
                if not prompt_usado:
                    prompt_usado = log_dict.get("etapa_1_extracao", {}).get("prompt_enviado", "")

                uris_esp = gabarito[pergunta]
                etapa_1 = log_dict.get("etapa_1_extracao", {})
                entidades_geradas = etapa_1.get("entidades_geradas", [])
                total_mencoes_extraidas_llm += len(entidades_geradas)
                
                etapa_3 = log_dict.get("etapa_3_filtragem")
                etapa_2 = log_dict.get("etapa_2_faiss", log_dict.get("etapa_2_bm25", log_dict.get("etapa_2_hibrida", {})))
                cand_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                if etapa_3:
                    uris_pred = etapa_3.get("uris_finais", [])
                else:
                    uris_pred = []
                    if cand_brutos and isinstance(cand_brutos[0], list):
                        for sublist in cand_brutos: uris_pred.extend(sublist)
                    elif cand_brutos:
                        uris_pred.extend(cand_brutos)

                uris_pred = list(dict.fromkeys([normalizar_uri(u) for u in uris_pred if u]))

                esp_ent = [u for u in uris_esp if eh_entidade(u)]
                esp_rel = [u for u in uris_esp if eh_relacao(u)]
                pred_ent = [u for u in uris_pred if eh_entidade(u)]
                pred_rel = [u for u in uris_pred if eh_relacao(u)]

                # Calcula Geral
                perguntas_avaliadas_geral += 1
                pg, rg, f1g = calcular_metricas(uris_pred, uris_esp)
                somas["geral"]["p"] += pg; somas["geral"]["r"] += rg; somas["geral"]["f1"] += f1g

                # 🌟 ISOLAMENTO DE ENTIDADES: Só computa se houver Entidade de ouro!
                metricas_k_locais = {}
                pe = re = f1e = px_pe = px_re = px_f1e = 0.0

                if esp_ent:
                    perguntas_com_entidades += 1
                    pe, re, f1e = calcular_metricas(pred_ent, esp_ent)
                    somas["ent"]["p"] += pe; somas["ent"]["r"] += re; somas["ent"]["f1"] += f1e

                    p_menc_e = [e.get("name", "") if isinstance(e, dict) else e for e in entidades_geradas]
                    e_menc_e = [u.split(":")[-1].replace("_", " ") for u in esp_ent] 
                    px_pe, px_re, px_f1e = calcular_proxy(p_menc_e, e_menc_e)
                    somas["proxy_ent"]["p"] += px_pe; somas["proxy_ent"]["r"] += px_re; somas["proxy_ent"]["f1"] += px_f1e

                    # Avaliação @K apenas para entidades válidas
                    if cand_brutos and isinstance(cand_brutos[0], list):
                        candidatos_por_entidade = cand_brutos
                    else:
                        candidatos_por_entidade = [cand_brutos[i : i + k_max_por_entidade] for i in range(0, len(cand_brutos), k_max_por_entidade)]

                    set_esp_ent = set(esp_ent)
                    for k in valores_k_teste:
                        top_k_plano = []
                        for sublista in candidatos_por_entidade:
                            top_k_plano.extend(sublista[:k])
                        
                        top_k_plano = list(dict.fromkeys([normalizar_uri(u) for u in top_k_plano if u]))
                        intersecao = set(top_k_plano).intersection(set_esp_ent)

                        if not top_k_plano: 
                            pk = rk = hk = 0.0
                        else:
                            pk = len(intersecao) / len(top_k_plano)
                            rk = len(intersecao) / len(set_esp_ent)
                            hk = 1.0 if intersecao else 0.0

                        somas_k[k]["p"] += pk; somas_k[k]["r"] += rk; somas_k[k]["h"] += hk
                        metricas_k_locais[f"@{k}"] = {
                            "precision": round(pk, 4), "recall": round(rk, 4), "hit": hk,
                            "acertos": len(intersecao), "total_candidatos_avaliados": len(top_k_plano)
                        }

                pr = rr = f1r = 0.0
                if esp_rel:
                    perguntas_com_relacoes += 1
                    pr, rr, f1r = calcular_metricas(pred_rel, esp_rel)
                    somas["rel"]["p"] += pr; somas["rel"]["r"] += rr; somas["rel"]["f1"] += f1r

                dados_saida_detalhamento.append({
                    "id": str(perguntas_avaliadas_geral),
                    "pergunta": pergunta,
                    "quantidade_mencoes_extraidas_llm": len(entidades_geradas),
                    "uris_esperadas": uris_esp,
                    "uris_preditas": uris_pred,
                    "metricas": {
                        "entidades": {"precision": round(pe, 4), "recall": round(re, 4), "f1": round(f1e, 4)},
                        "recuperacao_candidatos": metricas_k_locais if esp_ent else "N/A - Pergunta sem Q-Nodes no Gabarito"
                    }
                })

        if perguntas_avaliadas_geral == 0:
            continue

        div_ent = perguntas_com_entidades if perguntas_com_entidades > 0 else 1

        dados_saida = {
            "configuracoes_experimento": {
                "run_name": nome_base,
                "total_perguntas_dataset": perguntas_avaliadas_geral,
                "perguntas_COM_ENTIDADES_avaliadas": perguntas_com_entidades,
                "total_mencoes_extraidas_llm": total_mencoes_extraidas_llm,
                "media_mencoes_extraidas_llm_por_pergunta": round(
                    total_mencoes_extraidas_llm / perguntas_avaliadas_geral, 4
                ),
            },
            "resultados_finais_MACRO": {
                "entidades": {
                    "precision": round(somas["ent"]["p"] / div_ent, 4),
                    "recall": round(somas["ent"]["r"] / div_ent, 4),
                    "f1_score": round(somas["ent"]["f1"] / div_ent, 4)
                },
                "recuperacao_candidatos": {
                    f"@{k}": {
                        "precision": round(somas_k[k]["p"] / div_ent, 4),
                        "recall": round(somas_k[k]["r"] / div_ent, 4),
                        "hit_rate": round(somas_k[k]["h"] / div_ent, 4)
                    } for k in valores_k_teste
                }
            },
            "detalhamento_por_pergunta": dados_saida_detalhamento
        }

        with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
            json.dump(dados_saida, f_out, indent=4, ensure_ascii=False)
        print(f"Salvo com sucesso. Metrica de entidades validada sobre {perguntas_com_entidades} perguntas (ignorado {perguntas_avaliadas_geral - perguntas_com_entidades} sem entidade no gabarito).")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arquivos", nargs='+', required=True, help="Caminho ou padrão dos arquivos JSONL")
    parser.add_argument("--dataset", type=str, required=True, help="Caminho do arquivo de dataset")
    parser.add_argument("--dataset_module", type=str, required=False, help="Módulo do dataset (opcional)")
    args = parser.parse_args()

    lista_arquivos = []
    for padrao in args.arquivos:
        lista_arquivos.extend(glob.glob(padrao))
        
    converter_jsonl_para_metricas(lista_arquivos, args.dataset, args.dataset_module)
