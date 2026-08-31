import json
import os
import argparse
import importlib
import glob

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E MATEMÁTICA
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
    if not preditas or not esperadas: return 0.0, 0.0, 0.0
    preditas_corretas = sum(1 for p in preditas if any(mencao_compativel(p, e) for e in esperadas))
    esperadas_cobertas = sum(1 for e in esperadas if any(mencao_compativel(p, e) for p in preditas))
    precision = preditas_corretas / len(preditas)
    recall = esperadas_cobertas / len(esperadas)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

def nomes_extraidos(entidades_geradas):
    nomes = []
    if not isinstance(entidades_geradas, list): return nomes
    for entidade in entidades_geradas:
        nome = entidade.get("name", "") if isinstance(entidade, dict) else str(entidade)
        if nome.strip(): nomes.append(nome.strip().lower())
    return list(dict.fromkeys(nomes))

def rotulo_de_uri(uri):
    t = normalizar_uri(uri).rsplit("/", 1)[-1].split(":", 1)[-1].replace("_", " ").lower()
    import re
    return re.sub(r"[^a-z0-9]+", " ", t).strip()

# ==========================================
# 2. CARREGAMENTO DO GABARITO PURO
# ==========================================
def carregar_gabarito(caminho_dataset, dataset_module):
    print(f"📖 Carregando gabarito mestre de: {caminho_dataset}")
    adapter = importlib.import_module(dataset_module)
    dataset_formatado = adapter.carregar_dataset(caminho_dataset)
    
    gabarito = {}
    for item in dataset_formatado:
        gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item["uris_esperadas"]]
    return gabarito

# ==========================================
# 3. PROCESSAMENTO EM LOTE E DIAGNÓSTICO
# ==========================================
def reavaliar_lote(padrao_logs, out_dir, caminho_dataset, dataset_module, k_antigo, max_k_avaliar=50):
    arquivos = glob.glob(padrao_logs)
    if not arquivos:
        print(f"❌ Nenhum arquivo encontrado para o padrão: {padrao_logs}")
        return

    print(f"🔍 Encontrados {len(arquivos)} arquivos para reavaliar.")
    os.makedirs(out_dir, exist_ok=True)
    
    gabarito = carregar_gabarito(caminho_dataset, dataset_module)
    perguntas_no_dataset = set(gabarito.keys())

    for arquivo_log in arquivos:
        nome_base = os.path.basename(arquivo_log).replace(".jsonl", "")
        arquivo_saida = os.path.join(out_dir, f"metricas_reavaliadas_{nome_base}.json")
        arquivo_txt = os.path.join(out_dir, f"auditoria_{nome_base}.txt")
        
        print(f"\n⚙️ Processando e auditando: {os.path.basename(arquivo_log)}")

        resultados_detalhados = []
        
        # Variáveis de Auditoria
        perguntas_vistas_log = {}
        perguntas_sem_entidades = []
        linhas_malformadas = 0

        somas = {
            "geral": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_ent": {"p": 0.0, "r": 0.0, "f1": 0.0},
            "proxy_rel": {"p": 0.0, "r": 0.0, "f1": 0.0},
        }
        
        valores_k_teste = list(range(1, min(k_antigo + 1, max_k_avaliar + 1)))
        somas_k = {k: {"p": 0.0, "r": 0.0, "h": 0.0} for k in valores_k_teste}
        total_avaliado = 0

        with open(arquivo_log, 'r', encoding='utf-8') as f:
            for linha in f:
                if not linha.strip(): continue
                try: 
                    item_log = json.loads(linha)
                except: 
                    linhas_malformadas += 1
                    continue
                
                pergunta = item_log.get("pergunta", "")
                
                # Rastreio de Duplicatas
                if pergunta in perguntas_vistas_log:
                    perguntas_vistas_log[pergunta] += 1
                else:
                    perguntas_vistas_log[pergunta] = 1

                if pergunta not in gabarito:
                    continue # Só avalia o que está no gabarito
                
                total_avaliado += 1
                uris_esp = gabarito[pergunta]
                
                # Extração
                etapa_1 = item_log.get("etapa_1_extracao", {})
                entidades_geradas = etapa_1.get("entidades_geradas", [])
                
                etapa_2 = item_log.get("etapa_2_faiss", item_log.get("etapa_2_bm25", item_log.get("etapa_2_hibrida", {})))
                candidatos_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                etapa_3 = item_log.get("etapa_3_filtragem") or {}
                uris_pred = [normalizar_uri(u) for u in etapa_3.get("uris_finais", [])]

                # Segregação
                esp_ent = [u for u in uris_esp if eh_entidade(u)]
                esp_rel = [u for u in uris_esp if eh_relacao(u)]
                pred_ent = [u for u in uris_pred if eh_entidade(u)]
                pred_rel = [u for u in uris_pred if eh_relacao(u)]

                # Auditoria: Pergunta "Culpada" pelo falso positivo de Relações
                if not esp_ent and esp_rel:
                    perguntas_sem_entidades.append(pergunta)

                # Métricas Gerais
                pg, rg, f1g = calcular_metricas(uris_pred, uris_esp)
                pe, re, f1e = calcular_metricas(pred_ent, esp_ent)
                pr, rr, f1r = calcular_metricas(pred_rel, esp_rel)
                
                somas["geral"]["p"] += pg; somas["geral"]["r"] += rg; somas["geral"]["f1"] += f1g
                somas["ent"]["p"] += pe; somas["ent"]["r"] += re; somas["ent"]["f1"] += f1e
                somas["rel"]["p"] += pr; somas["rel"]["r"] += rr; somas["rel"]["f1"] += f1r

                # Proxy
                pred_menc_ent = nomes_extraidos([e for e in entidades_geradas])
                esp_menc_ent = list(dict.fromkeys([rotulo_de_uri(u) for u in esp_ent if u]))
                esp_menc_rel = list(dict.fromkeys([rotulo_de_uri(u) for u in esp_rel if u]))
                
                px_pe, px_re, px_f1e = calcular_proxy(pred_menc_ent, esp_menc_ent)
                px_pr, px_rr, px_f1r = calcular_proxy([], esp_menc_rel)
                
                somas["proxy_ent"]["p"] += px_pe; somas["proxy_ent"]["r"] += px_re; somas["proxy_ent"]["f1"] += px_f1e
                somas["proxy_rel"]["p"] += px_pr; somas["proxy_rel"]["r"] += px_rr; somas["proxy_rel"]["f1"] += px_f1r

                # Recuperação @K
                metricas_k_locais = {}
                set_esp_ent = set(esp_ent)
                
                if candidatos_brutos and not isinstance(candidatos_brutos[0], list):
                    num_entidades = len(entidades_geradas) if entidades_geradas else 1
                    candidatos_por_entidade = [candidatos_brutos[i*k_antigo : (i+1)*k_antigo] for i in range(num_entidades)]
                else:
                    candidatos_por_entidade = candidatos_brutos

                for k in valores_k_teste:
                    top_k_plano = []
                    for sublista in candidatos_por_entidade: top_k_plano.extend(sublista[:k])
                    
                    top_k_plano = list(dict.fromkeys(top_k_plano))
                    set_top_k = set(top_k_plano)
                    intersecao = set_top_k.intersection(set_esp_ent)

                    if not set_esp_ent or not top_k_plano: pk = rk = hk = 0.0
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

                resultados_detalhados.append({
                    "pergunta": pergunta,
                    "metricas": {
                        "geral": {"precision": round(pg, 4), "recall": round(rg, 4), "f1": round(f1g, 4)},
                        "entidades": {"precision": round(pe, 4), "recall": round(re, 4), "f1": round(f1e, 4)},
                        "relacoes": {"precision": round(pr, 4), "recall": round(rr, 4), "f1": round(f1r, 4)},
                        "extracao_mencoes_proxy": {
                            "entidades": {"precision": round(px_pe, 4), "recall": round(px_re, 4), "f1": round(px_f1e, 4)},
                            "relacoes": {"precision": round(px_pr, 4), "recall": round(px_rr, 4), "f1": round(px_f1r, 4)}
                        },
                        "recuperacao_candidatos": metricas_k_locais
                    },
                    "uris_preditas": uris_pred,
                    "uris_esperadas": uris_esp
                })

        # =========================================================
        # GERAÇÃO DO LAUDO DE AUDITORIA (TXT)
        # =========================================================
        perguntas_unicas_log = set(perguntas_vistas_log.keys())
        faltantes = perguntas_no_dataset - perguntas_unicas_log
        orfas = perguntas_unicas_log - perguntas_no_dataset
        duplicadas = {p: c for p, c in perguntas_vistas_log.items() if c > 1}
        
        with open(arquivo_txt, 'w', encoding='utf-8') as f_txt:
            f_txt.write(f"AUDITORIA DO LOG: {nome_base}\n")
            f_txt.write("="*60 + "\n")
            f_txt.write(f"📊 RESUMO:\n")
            f_txt.write(f"  - Perguntas no Dataset original: {len(perguntas_no_dataset)}\n")
            f_txt.write(f"  - Perguntas únicas no Log:       {len(perguntas_unicas_log)}\n")
            f_txt.write(f"  - Total de execuções avaliadas:  {total_avaliado}\n")
            f_txt.write(f"  - Linhas com JSON quebrado:      {linhas_malformadas}\n")
            f_txt.write("="*60 + "\n\n")

            f_txt.write(f"⚠️ 1. PERGUNTAS FALTANTES ({len(faltantes)})\n")
            f_txt.write("   (Estão no dataset original, mas faltaram neste log)\n")
            if not faltantes: f_txt.write("   -> Nenhuma! Log 100% completo.\n")
            else:
                for p in faltantes: f_txt.write(f"   - {p}\n")
            
            f_txt.write(f"\n🔁 2. PERGUNTAS DUPLICADAS ({len(duplicadas)})\n")
            f_txt.write("   (O pipeline executou e salvou mais de uma vez)\n")
            if not duplicadas: f_txt.write("   -> Nenhuma duplicação encontrada.\n")
            else:
                for p, count in duplicadas.items(): f_txt.write(f"   - [{count}x] {p}\n")

            f_txt.write(f"\n👻 3. PERGUNTAS ÓRFÃS ({len(orfas)})\n")
            f_txt.write("   (Estão no log, mas não existem no dataset original fornecido)\n")
            if not orfas: f_txt.write("   -> Nenhuma pergunta órfã.\n")
            else:
                for p in orfas: f_txt.write(f"   - {p}\n")

            f_txt.write(f"\n🐛 4. CAUSADORES DE FALSOS POSITIVOS DE RELAÇÃO ({len(perguntas_sem_entidades)})\n")
            f_txt.write("   (Perguntas que não buscam entidades, apenas propriedades/classes.\n")
            f_txt.write("    Na matemática antiga, como o pipeline não extraía relações,\n")
            f_txt.write("    a falta de predição gerava um 'True Negative' inflacionando o F1).\n")
            if not perguntas_sem_entidades: f_txt.write("   -> Nenhuma.\n")
            else:
                for p in perguntas_sem_entidades: f_txt.write(f"   - {p}\n")

        # =========================================================
        # SALVAMENTO DO JSON REAVALIADO
        # =========================================================
        if total_avaliado == 0:
            print(f"  ⚠️ Nenhuma pergunta validada para {os.path.basename(arquivo_log)}. TXT de auditoria gerado.")
            continue

        relatorio_final = {
            "configuracoes_experimento": {
                "aviso": "REAVALIADO EM LOTE.",
                "total_avaliado": total_avaliado,
                "perguntas_faltantes": len(faltantes),
                "perguntas_duplicadas_ignoradas": len(duplicadas)
            },
            "resultados_finais_MACRO": {
                "geral": {"precision": round(somas["geral"]["p"] / total_avaliado, 4), "recall": round(somas["geral"]["r"] / total_avaliado, 4), "f1_score": round(somas["geral"]["f1"] / total_avaliado, 4)},
                "entidades": {"precision": round(somas["ent"]["p"] / total_avaliado, 4), "recall": round(somas["ent"]["r"] / total_avaliado, 4), "f1_score": round(somas["ent"]["f1"] / total_avaliado, 4)},
                "relacoes": {"precision": round(somas["rel"]["p"] / total_avaliado, 4), "recall": round(somas["rel"]["r"] / total_avaliado, 4), "f1_score": round(somas["rel"]["f1"] / total_avaliado, 4)},
                "extracao_mencoes_proxy": {
                    "entidades": {"precision": round(somas["proxy_ent"]["p"] / total_avaliado, 4), "recall": round(somas["proxy_ent"]["r"] / total_avaliado, 4), "f1_score": round(somas["proxy_ent"]["f1"] / total_avaliado, 4)},
                    "relacoes": {"precision": round(somas["proxy_rel"]["p"] / total_avaliado, 4), "recall": round(somas["proxy_rel"]["r"] / total_avaliado, 4), "f1_score": round(somas["proxy_rel"]["f1"] / total_avaliado, 4)}
                },
                "recuperacao_candidatos": {
                    f"@{k}": {"precision": round(somas_k[k]["p"] / total_avaliado, 4), "recall": round(somas_k[k]["r"] / total_avaliado, 4), "hit_rate": round(somas_k[k]["h"] / total_avaliado, 4)}
                    for k in valores_k_teste
                }
            },
            "detalhamento_por_pergunta": resultados_detalhados
        }

        with open(arquivo_saida, 'w', encoding='utf-8') as f:
            json.dump(relatorio_final, f, indent=4, ensure_ascii=False)

        print(f"  ✅ JSON Reavaliado Salvo em: {arquivo_saida}")
        print(f"  ✅ TXT de Auditoria Salvo em: {arquivo_txt}")

    print("\n🎉 Processamento em lote concluído!")

if __name__ == "__main__":
    import sys
    diretorio_atual = os.path.dirname(os.path.abspath(__file__))
    raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
    if raiz_projeto not in sys.path:
        sys.path.insert(0, raiz_projeto)

    parser = argparse.ArgumentParser(description="Reavalia logs antigos em LOTE e gera auditoria em TXT.")
    parser.add_argument("--logs_pattern", required=True, help="Padrão dos logs (ex: 'resultados/antigos/*.jsonl')")
    parser.add_argument("--out_dir", required=True, help="Pasta de saída (ex: 'resultados/reavaliados')")
    parser.add_argument("--dataset", required=True, help="Caminho do arquivo do dataset (QALD/LC-QuAD)")
    parser.add_argument("--dataset_module", required=True, help="Ex: src.adapters.lcquad")
    parser.add_argument("--k_antigo", type=int, required=True, help="O K por entidade usado nesses logs (ex: 8, 15, 20)")

    args = parser.parse_args()
    reavaliar_lote(args.logs_pattern, args.out_dir, args.dataset, args.dataset_module, args.k_antigo)