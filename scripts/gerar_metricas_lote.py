<<<<<<< HEAD
import json
import glob
import argparse
import os
import importlib
import re
import sys

# Garante que o Python consiga importar a pasta 'src'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E CATEGORIZAÇÃO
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
    return list(dict.fromkeys(normalizar_uri(uri) for uri in encontradas if normalizar_uri(uri)))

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
        if k not in prefix_dict: prefix_dict[k] = v

    termo_prefixado_pattern = re.compile(r"(?<!PREFIX )([a-zA-Z0-9_\-]+):([a-zA-Z0-9_\-\(\)\.\,'\+%:]+)")
    sparql_expandido = sparql
    for match in termo_prefixado_pattern.finditer(sparql):
        prefixo = match.group(1); termo = match.group(2)
        if prefixo in prefix_dict:
            sparql_expandido = sparql_expandido.replace(f"{prefixo}:{termo}", f"<{prefix_dict[prefixo]}{termo}>")

    return extrair_uris_dbpedia(sparql_expandido)

# ==========================================
# 2. CARREGAMENTO DO GABARITO E K DINÂMICO
# ==========================================
def mapear_gabarito_dataset(caminho_dataset_original, dataset_module=None):
    gabarito = {}
    print(f"📖 Carregando gabarito de: {caminho_dataset_original}")
    if dataset_module:
        adapter = importlib.import_module(dataset_module)
        for item in adapter.carregar_dataset(caminho_dataset_original):
            gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item.get("uris_esperadas", [])]
        return gabarito

    with open(caminho_dataset_original, "r", encoding="utf-8") as f:
        dados = json.load(f)
        questoes = dados.get("questions", dados if isinstance(dados, list) else [])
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
            gabarito[pergunta_en] = [normalizar_uri(u) for u in extrair_uris_do_sparql(sparql_str)]
    return gabarito

def extrair_k_do_caminho(caminho):
    match = re.search(r"_K(\d+(?:_\d+)*)", caminho, re.IGNORECASE)
    if match:
        numeros = match.group(1).split('_')
        soma_k = sum(int(num) for num in numeros)
        return soma_k
    return 50 # Fallback 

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
    return predita.lower() == esperada.lower() or predita.lower() in esperada.lower() or esperada.lower() in predita.lower()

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

        print(f"\n⚙️ Processando: {nome_base} (K deduzido: {k_max_por_entidade})")
        
        dados_saida = {
            "configuracoes_experimento": {},
            "resultados_finais_MACRO": {},
            "detalhamento_por_pergunta": []
        }
        
        somas = {
            "geral": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
        }
        
        valores_k_teste = list(range(1, k_max_por_entidade + 1))
        somas_k = {k: {"p": 0.0, "r": 0.0, "h": 0.0} for k in valores_k_teste}
        perguntas_avaliadas = 0
        prompt_usado = ""

        with open(arquivo_jsonl, 'r', encoding='utf-8') as f_in:
            for linha in f_in:
                if not linha.strip(): continue
                try: log_dict = json.loads(linha)
                except json.JSONDecodeError: continue
                
                pergunta = log_dict.get("pergunta", "")
                if pergunta not in gabarito: continue
                
                # Salva o prompt do primeiro item para o cabeçalho
                if not prompt_usado:
                    prompt_usado = log_dict.get("etapa_1_extracao", {}).get("prompt_enviado", "")

                perguntas_avaliadas += 1
                uris_esp = gabarito[pergunta]
                
                etapa_3 = log_dict.get("etapa_3_filtragem")
                etapa_2 = log_dict.get("etapa_2_faiss", log_dict.get("etapa_2_bm25", log_dict.get("etapa_2_hibrida", {})))
                cand_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                # ==========================================
                # O PULO DO GATO: FLATTEN DE TODOS OS CANDIDATOS
                # (Igual ao seu sistema legado sem filtro)
                # ==========================================
                if etapa_3:
                    uris_pred = etapa_3.get("uris_finais", [])
                else:
                    uris_pred = []
                    if cand_brutos and isinstance(cand_brutos[0], list):
                        for sublist in cand_brutos:
                            uris_pred.extend(sublist)
                    elif cand_brutos:
                        uris_pred.extend(cand_brutos)

                # Remove duplicatas mantendo a ordem para não prejudicar as métricas globais
                uris_pred = list(dict.fromkeys([normalizar_uri(u) for u in uris_pred]))

                esp_ent = [u for u in uris_esp if eh_entidade(u)]
                esp_rel = [u for u in uris_esp if eh_relacao(u)]
                pred_ent = [u for u in uris_pred if eh_entidade(u)]
                pred_rel = [u for u in uris_pred if eh_relacao(u)]

                # Calcula Métricas Finais
                pg, rg, f1g = calcular_metricas(uris_pred, uris_esp)
                pe, re, f1e = calcular_metricas(pred_ent, esp_ent)
                pr, rr, f1r = calcular_metricas(pred_rel, esp_rel)

                somas["geral"]["p"] += pg; somas["geral"]["r"] += rg; somas["geral"]["f1"] += f1g
                somas["ent"]["p"] += pe; somas["ent"]["r"] += re; somas["ent"]["f1"] += f1e
                somas["rel"]["p"] += pr; somas["rel"]["r"] += rr; somas["rel"]["f1"] += f1r

                # Proxy Metrics (Criadas a partir da Etapa 1 e Gabarito)
                etapa_1 = log_dict.get("etapa_1_extracao", {})
                entidades_geradas = etapa_1.get("entidades_geradas", [])
                p_menc_e = [e.get("name", "") if isinstance(e, dict) else e for e in entidades_geradas]
                e_menc_e = [u.split(":")[-1].replace("_", " ") for u in esp_ent] 
                
                px_pe, px_re, px_f1e = calcular_proxy(p_menc_e, e_menc_e)
                somas["proxy_ent"]["p"] += px_pe; somas["proxy_ent"]["r"] += px_re; somas["proxy_ent"]["f1"] += px_f1e

                # Avaliação de Candidatos (@K)
                if cand_brutos and isinstance(cand_brutos[0], list):
                    candidatos_por_entidade = cand_brutos
                else:
                    candidatos_por_entidade = [cand_brutos[i : i + k_max_por_entidade] for i in range(0, len(cand_brutos), k_max_por_entidade)]

                metricas_k_locais = {}
                set_esp_ent = set(esp_ent)

                for k in valores_k_teste:
                    top_k_plano = []
                    for sublista in candidatos_por_entidade:
                        top_k_plano.extend(sublista[:k])
                    
                    top_k_plano = list(dict.fromkeys(top_k_plano))
                    intersecao = set(top_k_plano).intersection(set_esp_ent)

                    if not set_esp_ent or not top_k_plano: 
                        pk = rk = hk = 0.0
                    else:
                        pk = len(intersecao) / len(top_k_plano)
                        rk = len(intersecao) / len(set_esp_ent)
                        hk = 1.0 if intersecao else 0.0

                    somas_k[k]["p"] += pk; somas_k[k]["r"] += rk; somas_k[k]["h"] += hk
                    
                    metricas_k_locais[f"@{k}"] = {
                        "precision": round(pk, 4), "recall": round(rk, 4), "hit": hk,
                        "acertos": len(intersecao), "total_candidatos_avaliados": len(top_k_plano),
                        "total_esperadas": len(set_esp_ent)
                    }

                # Monta a estrutura JSON da Pergunta
                dados_saida["detalhamento_por_pergunta"].append({
                    "id": str(perguntas_avaliadas), # Simulando o ID para bater com seu JSON
                    "pergunta": pergunta,
                    "uris_esperadas": uris_esp,
                    "uris_preditas": uris_pred,
                    "metricas": {
                        "geral": {"precision": round(pg, 4), "recall": round(rg, 4), "f1": round(f1g, 4)},
                        "entidades": {"precision": round(pe, 4), "recall": round(re, 4), "f1": round(f1e, 4)},
                        "relacoes": {"precision": round(pr, 4), "recall": round(rr, 4), "f1": round(f1r, 4)},
                        "extracao_mencoes_proxy": {
                            "entidades": {"precision": round(px_pe, 4), "recall": round(px_re, 4), "f1": round(px_f1e, 4)},
                            "relacoes": {"precision": 0.0, "recall": 0.0, "f1": 0.0} 
                        },
                        "recuperacao_candidatos": metricas_k_locais
                    }
                })

        if perguntas_avaliadas == 0:
            print(f"⚠️ Nenhuma pergunta compatível avaliada em {nome_base}.")
            continue

        # ==========================================
        # CONSTRUINDO O CABEÇALHO DO EXPERIMENTO
        # ==========================================
        dados_saida["configuracoes_experimento"] = {
            "run_name": nome_base,
            "dataset": caminho_dataset_original,
            "adaptador_usado": dataset_module or "N/A",
            "metodo_usado": "Estudo de Ablacao em Lote (Sem Filtro LLM)",
            "total_avaliado": perguntas_avaliadas,
            "identidade_pipeline": {
                "nome_pipeline": nome_base.replace("log_qualitativo_", ""),
                "detalhes_metodologia": f"Recuperacao baseada no arquivo {nome_base}.jsonl. Os candidatos foram achatados (flatten) para servir como resposta final da predicao.",
                "modelo_llm": "gemma3:12b",
                "top_k_faiss": k_max_por_entidade,
                "usar_cache_de": f"{nome_base}.jsonl",
                "prompts_utilizados": {
                    "extracao": prompt_usado,
                    "filtragem": "N/A - Pipeline rodado sem etapa de filtragem."
                }
            }
        }

        # Monta as Métricas MACRO
        dados_saida["resultados_finais_MACRO"] = {
            "geral": {
                "precision": round(somas["geral"]["p"] / perguntas_avaliadas, 4),
                "recall": round(somas["geral"]["r"] / perguntas_avaliadas, 4),
                "f1_score": round(somas["geral"]["f1"] / perguntas_avaliadas, 4)
            },
            "entidades": {
                "precision": round(somas["ent"]["p"] / perguntas_avaliadas, 4),
                "recall": round(somas["ent"]["r"] / perguntas_avaliadas, 4),
                "f1_score": round(somas["ent"]["f1"] / perguntas_avaliadas, 4)
            },
            "relacoes": {
                "precision": round(somas["rel"]["p"] / perguntas_avaliadas, 4),
                "recall": round(somas["rel"]["r"] / perguntas_avaliadas, 4),
                "f1_score": round(somas["rel"]["f1"] / perguntas_avaliadas, 4)
            },
            "extracao_mencoes_proxy": {
                "entidades": {
                    "precision": round(somas["proxy_ent"]["p"] / perguntas_avaliadas, 4),
                    "recall": round(somas["proxy_ent"]["r"] / perguntas_avaliadas, 4),
                    "f1_score": round(somas["proxy_ent"]["f1"] / perguntas_avaliadas, 4)
                },
                "relacoes": {
                    "precision": 0.0,
                    "recall": 0.0,
                    "f1_score": 0.0
                },
                "observacao": "Proxy calculada comparando nomes extraidos pelo LLM com rotulos derivados das URIs esperadas; nao substitui gold standard manual de mencoes/spans."
            },
            "recuperacao_candidatos": {
                f"@{k}": {
                    "precision": round(somas_k[k]["p"] / perguntas_avaliadas, 4),
                    "recall": round(somas_k[k]["r"] / perguntas_avaliadas, 4),
                    "hit_rate": round(somas_k[k]["h"] / perguntas_avaliadas, 4)
                } for k in valores_k_teste
            }
        }

        with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
            json.dump(dados_saida, f_out, indent=4, ensure_ascii=False)
        print(f"✅ Salvo com sucesso: {arquivo_saida}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arquivos", nargs='+', required=True, help="Caminho ou padrão dos arquivos JSONL (ex: 'resultados/*.jsonl')")
    parser.add_argument("--dataset", type=str, required=True, help="Caminho do arquivo de dataset")
    parser.add_argument("--dataset_module", type=str, required=False, help="Módulo do dataset (opcional)")
    args = parser.parse_args()

    lista_arquivos = []
    for padrao in args.arquivos:
        lista_arquivos.extend(glob.glob(padrao))
        
=======
import json
import glob
import argparse
import os
import importlib
import re
import sys

# Garante que o Python consiga importar a pasta 'src'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E CATEGORIZAÇÃO
# ==========================================
# REGEX Universal: Captura tanto DBpedia quanto Wikidata
UNIVERSAL_URI_PATTERN = re.compile(
    r"(http://dbpedia\.org/(?:resource/Category:|resource|ontology|property|class/yago)/[a-zA-Z0-9_\-\(\)\.\,'\+%:]+|http://www\.wikidata\.org/(?:entity|prop(?:/direct|/statement|/qualifier)?)/[QP][0-9]+)"
)

def normalizar_uri(uri):
    if not uri: return ""
    uri = str(uri).strip().strip("<>")
    
    # DBpedia
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://dbpedia.org/class/yago/", "yago:")
    if uri.startswith("dbr:Category:"):
        uri = uri.replace("dbr:Category:", "dbc:") 
        
    # Wikidata - FORÇANDO O ACHATAMENTO (Tudo vira wdt:)
    uri = uri.replace("http://www.wikidata.org/prop/direct/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/statement/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/qualifier/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/entity/", "wd:")
        
    uri = uri.strip()

    # O filtro de lixo agora só precisa pegar wdt: e wd:
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:", "wd:", "wdt:"]:
        return ""
        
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

    # Fallbacks mesclados (DBpedia + Wikidata)
    fallbacks = {
        "res": "http://dbpedia.org/resource/",
        "dbr": "http://dbpedia.org/resource/",
        "dbo": "http://dbpedia.org/ontology/",
        "dbp": "http://dbpedia.org/property/",
        "dbc": "http://dbpedia.org/resource/Category:",
        "yago": "http://dbpedia.org/class/yago/",
        "wd": "http://www.wikidata.org/entity/",
        "wdt": "http://www.wikidata.org/prop/direct/",
        "p": "http://www.wikidata.org/prop/",
        "ps": "http://www.wikidata.org/prop/statement/",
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
    print(f"📖 Carregando gabarito de: {caminho_dataset_original}")
    if dataset_module:
        adapter = importlib.import_module(dataset_module)
        # Suporta adapter universal (DBpedia e LC-QuAD2)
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
                    pergunta_en = q.get("string", "").strip()
                    break
            if not pergunta_en and item.get("question"):
                pergunta_en = item["question"][0].get("string", "").strip()
            
            # Se for formato LC-QuAD 2 direto (fallback extremo)
            if not pergunta_en and "question" in item and isinstance(item["question"], str):
                pergunta_en = item["question"]

            query_obj = item.get("query", {})
            sparql_str = item.get("sparql_wikidata", item.get("sparql", "")) if not query_obj else (query_obj.get("sparql", "") if isinstance(query_obj, dict) else str(query_obj))
            
            gabarito[pergunta_en] = [normalizar_uri(u) for u in extrair_uris_do_sparql(sparql_str) if u]
    return gabarito

def extrair_k_do_caminho(caminho):
    match = re.search(r"_K(\d+(?:_\d+)*)", caminho, re.IGNORECASE)
    if match:
        numeros = match.group(1).split('_')
        soma_k = sum(int(num) for num in numeros)
        return soma_k
    return 50 # Fallback 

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
    return predita.lower() == esperada.lower() or predita.lower() in esperada.lower() or esperada.lower() in predita.lower()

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

        print(f"\n⚙️ Processando: {nome_base} (K deduzido: {k_max_por_entidade})")
        
        dados_saida = {
            "configuracoes_experimento": {},
            "resultados_finais_MACRO": {},
            "detalhamento_por_pergunta": []
        }
        
        somas = {
            "geral": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
        }
        
        valores_k_teste = list(range(1, k_max_por_entidade + 1))
        somas_k = {k: {"p": 0.0, "r": 0.0, "h": 0.0} for k in valores_k_teste}
        perguntas_avaliadas = 0
        prompt_usado = ""

        with open(arquivo_jsonl, 'r', encoding='utf-8') as f_in:
            for linha in f_in:
                if not linha.strip(): continue
                try: log_dict = json.loads(linha)
                except json.JSONDecodeError: continue
                
                pergunta = log_dict.get("pergunta", "")
                if pergunta not in gabarito or not gabarito[pergunta]: continue
                
                # Salva o prompt do primeiro item para o cabeçalho
                if not prompt_usado:
                    prompt_usado = log_dict.get("etapa_1_extracao", {}).get("prompt_enviado", "")

                perguntas_avaliadas += 1
                uris_esp = gabarito[pergunta]
                
                etapa_3 = log_dict.get("etapa_3_filtragem")
                etapa_2 = log_dict.get("etapa_2_faiss", log_dict.get("etapa_2_bm25", log_dict.get("etapa_2_hibrida", {})))
                cand_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                # FLATTEN DOS CANDIDATOS
                if etapa_3:
                    uris_pred = etapa_3.get("uris_finais", [])
                else:
                    uris_pred = []
                    if cand_brutos and isinstance(cand_brutos[0], list):
                        for sublist in cand_brutos:
                            uris_pred.extend(sublist)
                    elif cand_brutos:
                        uris_pred.extend(cand_brutos)

                uris_pred = list(dict.fromkeys([normalizar_uri(u) for u in uris_pred if u]))

                esp_ent = [u for u in uris_esp if eh_entidade(u)]
                esp_rel = [u for u in uris_esp if eh_relacao(u)]
                pred_ent = [u for u in uris_pred if eh_entidade(u)]
                pred_rel = [u for u in uris_pred if eh_relacao(u)]

                # Calcula Métricas Finais
                pg, rg, f1g = calcular_metricas(uris_pred, uris_esp)
                pe, re, f1e = calcular_metricas(pred_ent, esp_ent)
                pr, rr, f1r = calcular_metricas(pred_rel, esp_rel)

                somas["geral"]["p"] += pg; somas["geral"]["r"] += rg; somas["geral"]["f1"] += f1g
                somas["ent"]["p"] += pe; somas["ent"]["r"] += re; somas["ent"]["f1"] += f1e
                somas["rel"]["p"] += pr; somas["rel"]["r"] += rr; somas["rel"]["f1"] += f1r

                # Proxy Metrics
                etapa_1 = log_dict.get("etapa_1_extracao", {})
                entidades_geradas = etapa_1.get("entidades_geradas", [])
                p_menc_e = [e.get("name", "") if isinstance(e, dict) else e for e in entidades_geradas]
                e_menc_e = [u.split(":")[-1].replace("_", " ") for u in esp_ent] 
                
                px_pe, px_re, px_f1e = calcular_proxy(p_menc_e, e_menc_e)
                somas["proxy_ent"]["p"] += px_pe; somas["proxy_ent"]["r"] += px_re; somas["proxy_ent"]["f1"] += px_f1e

                # Avaliação de Candidatos (@K)
                if cand_brutos and isinstance(cand_brutos[0], list):
                    candidatos_por_entidade = cand_brutos
                else:
                    candidatos_por_entidade = [cand_brutos[i : i + k_max_por_entidade] for i in range(0, len(cand_brutos), k_max_por_entidade)]

                metricas_k_locais = {}
                set_esp_ent = set(esp_ent)

                for k in valores_k_teste:
                    top_k_plano = []
                    for sublista in candidatos_por_entidade:
                        top_k_plano.extend(sublista[:k])
                    
                    top_k_plano = list(dict.fromkeys([normalizar_uri(u) for u in top_k_plano if u]))
                    intersecao = set(top_k_plano).intersection(set_esp_ent)

                    if not set_esp_ent or not top_k_plano: 
                        pk = rk = hk = 0.0
                    else:
                        pk = len(intersecao) / len(top_k_plano)
                        rk = len(intersecao) / len(set_esp_ent)
                        hk = 1.0 if intersecao else 0.0

                    somas_k[k]["p"] += pk; somas_k[k]["r"] += rk; somas_k[k]["h"] += hk
                    
                    metricas_k_locais[f"@{k}"] = {
                        "precision": round(pk, 4), "recall": round(rk, 4), "hit": hk,
                        "acertos": len(intersecao), "total_candidatos_avaliados": len(top_k_plano),
                        "total_esperadas": len(set_esp_ent)
                    }

                # Monta a estrutura JSON da Pergunta
                dados_saida["detalhamento_por_pergunta"].append({
                    "id": str(perguntas_avaliadas),
                    "pergunta": pergunta,
                    "uris_esperadas": uris_esp,
                    "uris_preditas": uris_pred,
                    "metricas": {
                        "geral": {"precision": round(pg, 4), "recall": round(rg, 4), "f1": round(f1g, 4)},
                        "entidades": {"precision": round(pe, 4), "recall": round(re, 4), "f1": round(f1e, 4)},
                        "relacoes": {"precision": round(pr, 4), "recall": round(rr, 4), "f1": round(f1r, 4)},
                        "extracao_mencoes_proxy": {
                            "entidades": {"precision": round(px_pe, 4), "recall": round(px_re, 4), "f1": round(px_f1e, 4)},
                            "relacoes": {"precision": 0.0, "recall": 0.0, "f1": 0.0} 
                        },
                        "recuperacao_candidatos": metricas_k_locais
                    }
                })

        if perguntas_avaliadas == 0:
            print(f"⚠️ Nenhuma pergunta compatível avaliada em {nome_base}.")
            continue

        # ==========================================
        # CONSTRUINDO O CABEÇALHO DO EXPERIMENTO
        # ==========================================
        dados_saida["configuracoes_experimento"] = {
            "run_name": nome_base,
            "dataset": caminho_dataset_original,
            "adaptador_usado": dataset_module or "N/A",
            "metodo_usado": "Estudo de Ablacao em Lote (Sem Filtro LLM)",
            "total_avaliado": perguntas_avaliadas,
            "identidade_pipeline": {
                "nome_pipeline": nome_base.replace("log_qualitativo_", ""),
                "detalhes_metodologia": f"Recuperacao baseada no arquivo {nome_base}.jsonl. Os candidatos foram achatados (flatten) para servir como resposta final da predicao.",
                "modelo_llm": "gemma3:12b",
                "top_k_faiss": k_max_por_entidade,
                "usar_cache_de": f"{nome_base}.jsonl",
                "prompts_utilizados": {
                    "extracao": prompt_usado,
                    "filtragem": "N/A - Pipeline rodado sem etapa de filtragem."
                }
            }
        }

        # Monta as Métricas MACRO
        dados_saida["resultados_finais_MACRO"] = {
            "geral": {
                "precision": round(somas["geral"]["p"] / perguntas_avaliadas, 4),
                "recall": round(somas["geral"]["r"] / perguntas_avaliadas, 4),
                "f1_score": round(somas["geral"]["f1"] / perguntas_avaliadas, 4)
            },
            "entidades": {
                "precision": round(somas["ent"]["p"] / perguntas_avaliadas, 4),
                "recall": round(somas["ent"]["r"] / perguntas_avaliadas, 4),
                "f1_score": round(somas["ent"]["f1"] / perguntas_avaliadas, 4)
            },
            "relacoes": {
                "precision": round(somas["rel"]["p"] / perguntas_avaliadas, 4),
                "recall": round(somas["rel"]["r"] / perguntas_avaliadas, 4),
                "f1_score": round(somas["rel"]["f1"] / perguntas_avaliadas, 4)
            },
            "extracao_mencoes_proxy": {
                "entidades": {
                    "precision": round(somas["proxy_ent"]["p"] / perguntas_avaliadas, 4),
                    "recall": round(somas["proxy_ent"]["r"] / perguntas_avaliadas, 4),
                    "f1_score": round(somas["proxy_ent"]["f1"] / perguntas_avaliadas, 4)
                },
                "relacoes": {
                    "precision": 0.0,
                    "recall": 0.0,
                    "f1_score": 0.0
                },
                "observacao": "Na Wikidata, a métrica proxy falhará naturalmente (pois compara um nome em inglês com um ID alfanumérico como Q42). Útil apenas para DBpedia."
            },
            "recuperacao_candidatos": {
                f"@{k}": {
                    "precision": round(somas_k[k]["p"] / perguntas_avaliadas, 4),
                    "recall": round(somas_k[k]["r"] / perguntas_avaliadas, 4),
                    "hit_rate": round(somas_k[k]["h"] / perguntas_avaliadas, 4)
                } for k in valores_k_teste
            }
        }

        with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
            json.dump(dados_saida, f_out, indent=4, ensure_ascii=False)
        print(f"✅ Salvo com sucesso: {arquivo_saida}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arquivos", nargs='+', required=True, help="Caminho ou padrão dos arquivos JSONL (ex: 'resultados/*.jsonl')")
    parser.add_argument("--dataset", type=str, required=True, help="Caminho do arquivo de dataset")
    parser.add_argument("--dataset_module", type=str, required=False, help="Módulo do dataset (opcional)")
    args = parser.parse_args()

    lista_arquivos = []
    for padrao in args.arquivos:
        lista_arquivos.extend(glob.glob(padrao))
        
>>>>>>> 2922fdc9ff269692f8344fda3f7816c5411d103a
    converter_jsonl_para_metricas(lista_arquivos, args.dataset, args.dataset_module)