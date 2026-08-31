import json
import glob
import argparse
import os
import importlib
import sys
import re
import re

# Garante que o Python consiga importar a pasta 'src'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E CARREGAMENTO
# 1. FUNÇÕES DE NORMALIZAÇÃO E CARREGAMENTO
# ==========================================
def normalizar_uri(uri):
    if not uri: return ""
    uri = str(uri).strip().strip("<>")
    
    # DBpedia
    # DBpedia
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://dbpedia.org/class/yago/", "yago:")
    if uri.startswith("dbr:Category:"):
        uri = uri.replace("dbr:Category:", "dbc:") 
        
    # Wikidata
    uri = uri.replace("http://www.wikidata.org/prop/direct/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/statement/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/qualifier/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/entity/", "wd:")
        
    # Wikidata
    uri = uri.replace("http://www.wikidata.org/prop/direct/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/statement/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/qualifier/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/entity/", "wd:")
        
    uri = uri.strip()
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:", "wd:", "wdt:"]:
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:", "wd:", "wdt:"]:
        return ""
    return uri

def categorizar_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("wd:"): return "recurso"
    if uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("wd:"): return "recurso"
    elif uri.startswith("yago:"): return "classe_yago"
    elif uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper(): return "classe_ontologia"
    elif uri.startswith("dbp:") or uri.startswith("wdt:") or uri.startswith("p:") or uri.startswith("ps:") or uri.startswith("pq:") or (uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()): return "propriedade"
    elif uri.startswith("dbp:") or uri.startswith("wdt:") or uri.startswith("p:") or uri.startswith("ps:") or uri.startswith("pq:") or (uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()): return "propriedade"
    return "outro"

def extrair_k_do_caminho(caminho):
    match = re.search(r"_K(\d+(?:_\d+)*)", caminho, re.IGNORECASE)
    if match:
        numeros = match.group(1).split('_')
        soma_k = sum(int(num) for num in numeros)
        return soma_k
    return 50 # Fallback 

def carregar_dicionarios_kg(caminhos_dicts):
    kg_map = {}
    if not caminhos_dicts:
        return kg_map
        
    print("📚 Carregando dicionários para extração de contexto do gabarito...")
    for caminho in caminhos_dicts:
        for c in glob.glob(caminho):
            print(f" -> Lendo: {os.path.basename(c)}")
            with open(c, 'r', encoding='utf-8') as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    # O PULO DO GATO: Normaliza a chave do JSON para o mesmo formato do gabarito!
                    for key, value in dados.items():
                        chave_normalizada = normalizar_uri(key)
                        if chave_normalizada:
                            kg_map[chave_normalizada] = value
                else:
                    print(f"    ⚠️ Aviso: '{os.path.basename(c)}' ignorado. É uma lista (mapping).")
    return kg_map

# ==========================================
# 2. CARREGAMENTO DO GABARITO
# ==========================================
def carregar_gabarito(caminho_dataset, dataset_module=None):
    gabarito = {}
    if not caminho_dataset or not os.path.exists(caminho_dataset):
        return gabarito
        
    print(f"📖 Carregando gabarito de: {caminho_dataset}")
    if dataset_module:
        adapter = importlib.import_module(dataset_module)
        func_carregar = getattr(adapter, "carregar_dataset_lcquad2", getattr(adapter, "carregar_dataset", None))
        for item in func_carregar(caminho_dataset):
            gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item.get("uris_esperadas", []) if u]
        func_carregar = getattr(adapter, "carregar_dataset_lcquad2", getattr(adapter, "carregar_dataset", None))
        for item in func_carregar(caminho_dataset):
            gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item.get("uris_esperadas", []) if u]
    else:
        with open(caminho_dataset, 'r', encoding='utf-8') as f:
            dados = json.load(f)
            questoes = dados.get("questions", dados if isinstance(dados, list) else [])
            for item in questoes:
            questoes = dados.get("questions", dados if isinstance(dados, list) else [])
            for item in questoes:
                pergunta = item.get("question", item.get("pergunta", ""))
                if isinstance(pergunta, list) and len(pergunta) > 0 and isinstance(pergunta[0], dict):
                    pergunta = next((q.get("string") for q in pergunta if q.get("language") == "en"), pergunta[0].get("string", ""))
                    
                if isinstance(pergunta, list) and len(pergunta) > 0 and isinstance(pergunta[0], dict):
                    pergunta = next((q.get("string") for q in pergunta if q.get("language") == "en"), pergunta[0].get("string", ""))
                    
                uris = item.get("target_uris", item.get("uris_esperadas", []))
                gabarito[pergunta] = [normalizar_uri(u) for u in uris if u]
                gabarito[pergunta] = [normalizar_uri(u) for u in uris if u]
    return gabarito

# ==========================================
# 3. GERAÇÃO DO COMPARATIVO
# ==========================================
def gerar_comparativo(arquivos, caminho_dataset, dataset_module, top_x=None, kg_map=None):
def gerar_comparativo(arquivos, caminho_dataset, dataset_module, top_x=None, kg_map=None):
    if not arquivos:
        print(f"❌ Nenhum log encontrado para os arquivos/padrões fornecidos.")
        return

    gabarito = carregar_gabarito(caminho_dataset, dataset_module) if caminho_dataset else {}
    dados_agrupados = {}
    estrategias = []

    print(f"🔍 Encontrados {len(arquivos)} arquivos de log para comparar.")

    # 1. Agrupar dados por pergunta
    for arquivo in arquivos:
        nome_estrategia = os.path.basename(arquivo).replace(".jsonl", "").replace("log_qualitativo_", "")
        estrategias.append(nome_estrategia)
        k_max = extrair_k_do_caminho(nome_estrategia)
        k_max = extrair_k_do_caminho(nome_estrategia)
        
        with open(arquivo, 'r', encoding='utf-8') as f:
            for linha in f:
                if not linha.strip(): continue
                try: dados = json.loads(linha)
                except: continue
                
                pergunta = dados.get("pergunta")
                if not pergunta or pergunta not in gabarito or not gabarito[pergunta]: continue
                if not pergunta or pergunta not in gabarito or not gabarito[pergunta]: continue
                
                if pergunta not in dados_agrupados:
                    dados_agrupados[pergunta] = {"gabarito": gabarito[pergunta], "logs": {}}
                
                etapa_1 = dados.get("etapa_1_extracao", {})
                mencoes_llm = [
                    f"'{e.get('name', '')}'" + (f" (Desc: {e.get('description', '')})" if e.get('description') else "")
                    if isinstance(e, dict) else f"'{e}'"
                    for e in etapa_1.get("entidades_geradas", [])
                ]
                
                etapa_2 = dados.get("etapa_2_faiss", dados.get("etapa_2_bm25", dados.get("etapa_2_hibrida", {})))
                cands_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                # O PULO DO GATO: Agrupar por menção
                if cands_brutos and isinstance(cands_brutos[0], list):
                    candidatos_por_mencao = cands_brutos
                else:
                    candidatos_por_mencao = [cands_brutos[i : i + k_max] for i in range(0, len(cands_brutos), k_max)]
                
                # Flattening total para o cálculo de Recall
                cands_flat_bruto = sum(candidatos_por_mencao, [])
                candidatos_set = {normalizar_uri(c) for c in cands_flat_bruto if normalizar_uri(c)}

                # Lógica do Top-X: Fatiar O COMEÇO DE CADA MENÇÃO
                top_x_ordenados = []
                if top_x is not None:
                    vistos = set()
                    for sublista_mencao in candidatos_por_mencao:
                        for c in sublista_mencao[:top_x]:
                            u = normalizar_uri(c)
                            if u and u not in vistos:
                                vistos.add(u)
                                top_x_ordenados.append(u)
                cands_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                # O PULO DO GATO: Agrupar por menção
                if cands_brutos and isinstance(cands_brutos[0], list):
                    candidatos_por_mencao = cands_brutos
                else:
                    candidatos_por_mencao = [cands_brutos[i : i + k_max] for i in range(0, len(cands_brutos), k_max)]
                
                # Flattening total para o cálculo de Recall
                cands_flat_bruto = sum(candidatos_por_mencao, [])
                candidatos_set = {normalizar_uri(c) for c in cands_flat_bruto if normalizar_uri(c)}

                # Lógica do Top-X: Fatiar O COMEÇO DE CADA MENÇÃO
                top_x_ordenados = []
                if top_x is not None:
                    vistos = set()
                    for sublista_mencao in candidatos_por_mencao:
                        for c in sublista_mencao[:top_x]:
                            u = normalizar_uri(c)
                            if u and u not in vistos:
                                vistos.add(u)
                                top_x_ordenados.append(u)

                dados_agrupados[pergunta]["logs"][nome_estrategia] = {
                    "mencoes": mencoes_llm,
                    "candidatos_set": candidatos_set,
                    "top_x_ordenados": top_x_ordenados
                    "candidatos_set": candidatos_set,
                    "top_x_ordenados": top_x_ordenados
                }

    # Variáveis para Resumo Global
    totais_esp = {"recurso": 0, "classe_ontologia": 0, "classe_yago": 0, "propriedade": 0}
    totais_hit = {est: {"recurso": 0, "classe_ontologia": 0, "classe_yago": 0, "propriedade": 0} for est in estrategias}

    arquivo_saida = os.path.join(os.path.dirname(arquivos[0]), "RELATORIO_COMPARATIVO_LOTE.txt")
    print(f"⚙️ Escrevendo relatório comparativo em: {arquivo_saida}")

    # 2. Escrever o relatório
    with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
        for pergunta, infos in dados_agrupados.items():
            esperadas = set(infos["gabarito"])
            
            esp_cat = {
                "recurso": {u for u in esperadas if categorizar_uri(u) == "recurso"},
                "classe_ontologia": {u for u in esperadas if categorizar_uri(u) == "classe_ontologia"},
                "classe_yago": {u for u in esperadas if categorizar_uri(u) == "classe_yago"},
                "propriedade": {u for u in esperadas if categorizar_uri(u) == "propriedade"}
            }

            for cat in esp_cat: totais_esp[cat] += len(esp_cat[cat])

            resultados_por_estrategia = []
            for est in estrategias:
                if est not in infos["logs"]: continue
                candidatos_est = infos["logs"][est]["candidatos_set"]
                candidatos_est = infos["logs"][est]["candidatos_set"]
                resultado_est = {"hits": set(), "misses": set()}
                for cat in ["recurso", "classe_ontologia", "classe_yago", "propriedade"]:
                    if esp_cat[cat]:
                        resultado_est["hits"].update(esp_cat[cat].intersection(candidatos_est))
                        resultado_est["misses"].update(esp_cat[cat] - candidatos_est)
                        resultado_est["hits"].update(esp_cat[cat].intersection(candidatos_est))
                        resultado_est["misses"].update(esp_cat[cat] - candidatos_est)
                resultados_por_estrategia.append(resultado_est)

            teve_divergencia = False
            if len(resultados_por_estrategia) > 1:
                primeiro = resultados_por_estrategia[0]
                for outro in resultados_por_estrategia[1:]:
                    if primeiro["hits"] != outro["hits"] or primeiro["misses"] != outro["misses"]:
                        teve_divergencia = True
                        break

            f_out.write("=" * 100 + "\n")
            f_out.write(f"🔥 [DIVERGÊNCIA DETECTADA]\n" if teve_divergencia else f"⚖️ [RESULTADO UNÂNIME]\n")
            f_out.write(f"🔥 [DIVERGÊNCIA DETECTADA]\n" if teve_divergencia else f"⚖️ [RESULTADO UNÂNIME]\n")
            f_out.write(f"📝 PERGUNTA: {pergunta}\n")
            f_out.write("=" * 100 + "\n")
            
            f_out.write("🎯 GABARITO OFICIAL:\n")
            if esp_cat["recurso"]: f_out.write(f"  🟩 RECURSOS: {list(esp_cat['recurso'])}\n")
            if esp_cat["classe_ontologia"]: f_out.write(f"  🟪 CLASSES (DBO): {list(esp_cat['classe_ontologia'])}\n")
            if esp_cat["classe_yago"]: f_out.write(f"  🟨 CLASSES YAGO: {list(esp_cat['classe_yago'])}\n")
            if esp_cat["propriedade"]: f_out.write(f"  🟦 PROPRIEDADES: {list(esp_cat['propriedade'])}\n")
            f_out.write("\n")

            # Itera sobre cada estratégia
            # Itera sobre cada estratégia
            for est in estrategias:
                if est not in infos["logs"]: continue
                log_est = infos["logs"][est]
                candidatos_set = log_est["candidatos_set"]
                top_x_ordenados = log_est["top_x_ordenados"]
                candidatos_set = log_est["candidatos_set"]
                top_x_ordenados = log_est["top_x_ordenados"]

                f_out.write(f"🚀 ESTRATÉGIA: {est}\n")
                f_out.write(f"🤖 EXTRAÇÃO: [{', '.join(log_est['mencoes'])}]\n\n")

                if top_x is not None and top_x_ordenados:
                    f_out.write(f"  🏆 TOP {top_x} RECUPERADOS (Por Menção):\n")
                    for i, cand in enumerate(top_x_ordenados, 1):
                        marcador = "✅" if cand in esperadas else "❌"
                        f_out.write(f"     {i}. [{marcador}] {cand}\n")
                    f_out.write("\n")

                if top_x is not None and top_x_ordenados:
                    f_out.write(f"  🏆 TOP {top_x} RECUPERADOS (Por Menção):\n")
                    for i, cand in enumerate(top_x_ordenados, 1):
                        marcador = "✅" if cand in esperadas else "❌"
                        f_out.write(f"     {i}. [{marcador}] {cand}\n")
                    f_out.write("\n")

                for cat, label, icon in [
                    ("recurso", "RECURSOS (dbr/wd)", "🟩"), 
                    ("recurso", "RECURSOS (dbr/wd)", "🟩"), 
                    ("classe_ontologia", "CLASSES (DBO)", "🟪"), 
                    ("classe_yago", "CLASSES YAGO", "🟨"), 
                    ("propriedade", "PROPRIEDADES (dbp/wdt)", "🟦")
                    ("propriedade", "PROPRIEDADES (dbp/wdt)", "🟦")
                ]:
                    if esp_cat[cat]:
                        hit = esp_cat[cat].intersection(candidatos_set)
                        miss = esp_cat[cat] - candidatos_set
                        hit = esp_cat[cat].intersection(candidatos_set)
                        miss = esp_cat[cat] - candidatos_set
                        recall = (len(hit) / len(esp_cat[cat]) * 100) if esp_cat[cat] else 0.0
                        totais_hit[est][cat] += len(hit)
                        
                        f_out.write(f"  {icon} {label} - Recall: {recall:.1f}%\n")
                        f_out.write(f"     ✅ ACERTOU: {list(hit) if hit else 'Nenhum'}\n")
                        f_out.write(f"     ❌ ERROU  : {list(miss) if miss else 'Nenhum'}\n")
                
                f_out.write("-" * 80 + "\n")
            
            if kg_map:
                f_out.write("📚 CONTEXTO DO GABARITO (Segundo o Knowledge Graph):\n")
                for uri_esp in esperadas:
                    uri_busca = uri_esp
                    dados_kg = kg_map.get(uri_busca)
                    
                    # Salva-vidas para artefatos de Regex do SPARQL (ex: "dbo:ArtificialSatellite)" )
                    if not dados_kg and uri_busca.endswith(')'):
                        dados_kg = kg_map.get(uri_busca.rstrip(')'))
                        
                    if not dados_kg:
                        dados_kg = {}
                    
                    nome = dados_kg.get("name", "N/A")
                    desc = dados_kg.get("description", "Sem descrição disponível.")
                    f_out.write(f"  🔹 {uri_esp}\n     Name: {nome}\n     Desc: {desc}\n\n")
            
            f_out.write("\n\n")

        # 3. Resumo Global Comparativo
        f_out.write("=" * 100 + "\n")
        f_out.write(f"📈 RESUMO GLOBAL COMPARATIVO ({len(dados_agrupados)} perguntas)\n")
        f_out.write("=" * 100 + "\n\n")

        for cat, label, icon in [
            ("recurso", "RECURSOS (dbr/dbc/wd)", "🟩"), 
            ("recurso", "RECURSOS (dbr/dbc/wd)", "🟩"), 
            ("classe_ontologia", "CLASSES (dbo)", "🟪"), 
            ("classe_yago", "CLASSES YAGO", "🟨"), 
            ("propriedade", "PROPRIEDADES (dbp/dbo/wdt)", "🟦")
            ("propriedade", "PROPRIEDADES (dbp/dbo/wdt)", "🟦")
        ]:
            if totais_esp[cat] > 0:
                f_out.write(f"{icon} {label}:\n")
                for est in estrategias:
                    hits = totais_hit[est][cat]
                    esp = totais_esp[cat]
                    f_out.write(f"   - {est}: {(hits/esp)*100:.2f}% ({hits}/{esp})\n")
                f_out.write("\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arquivos", nargs='+', required=True, help="Ex: resultados/comparativo_lote/*.jsonl")
    parser.add_argument("--dataset", type=str, required=True)
    parser.add_argument("--dataset_module", type=str, required=True)
    parser.add_argument("--top_x", type=int, default=None, help="Imprime os X primeiros candidatos de CADA menção extraída.")
    parser.add_argument("--dicts", nargs='*', default=[], help="Caminhos para os JSONs gerados na extração HDT (ex: data/*_entities.json)")
    parser.add_argument("--top_x", type=int, default=None, help="Imprime os X primeiros candidatos de CADA menção extraída.")
    parser.add_argument("--dicts", nargs='*', default=[], help="Caminhos para os JSONs gerados na extração HDT (ex: data/*_entities.json)")
    args = parser.parse_args()
    
    lista_arquivos = []
    for caminho in args.arquivos:
        lista_arquivos.extend(glob.glob(caminho))
        
    kg_map = carregar_dicionarios_kg(args.dicts)
    gerar_comparativo(lista_arquivos, args.dataset, args.dataset_module, args.top_x, kg_map)


# EXEMPLOS
"""
python scripts/comparar_logs_lote.py --arquivos "resultados/comparativo_lote_com_descricao_qald9/*.jsonl" --dataset datasets/qald9/qald-9-test-multilingual.json --dataset_module src.adapters.qald9 --top_x 5 --dicts /mnt/e/data/indexes/2016-10/dbpedia_2016_10_hdt_entities.json
"""