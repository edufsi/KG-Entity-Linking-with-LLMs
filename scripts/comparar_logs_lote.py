import json
import glob
import argparse
import os
import importlib
import sys
import re

try:
    import ijson
except ImportError:
    print("❌ A biblioteca 'ijson' não está instalada. Execute: pip install ijson")
    sys.exit(1)

# Garante que o Python consiga importar a pasta 'src'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO
# ==========================================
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
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:", "wd:", "wdt:"]:
        return ""
    return uri

def categorizar_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("wd:"): return "recurso"
    elif uri.startswith("yago:"): return "classe_yago"
    elif uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper(): return "classe_ontologia"
    elif uri.startswith("dbp:") or uri.startswith("wdt:") or uri.startswith("p:") or uri.startswith("ps:") or uri.startswith("pq:") or (uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()): return "propriedade"
    return "outro"

def extrair_k_do_caminho(caminho):
    match = re.search(r"_K(\d+(?:_\d+)*)", caminho, re.IGNORECASE)
    if match:
        return sum(int(num) for num in match.group(1).split('_'))
    return 50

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
    else:
        with open(caminho_dataset, 'r', encoding='utf-8') as f:
            dados = json.load(f)
            questoes = dados.get("questions", dados if isinstance(dados, list) else [])
            for item in questoes:
                pergunta = item.get("question", item.get("pergunta", ""))
                if isinstance(pergunta, list) and len(pergunta) > 0 and isinstance(pergunta[0], dict):
                    pergunta = next((q.get("string") for q in pergunta if q.get("language") == "en"), pergunta[0].get("string", ""))
                    
                uris = item.get("target_uris", item.get("uris_esperadas", []))
                gabarito[pergunta] = [normalizar_uri(u) for u in uris if u]
    return gabarito

# ==========================================
# 3. EXTRAÇÃO DE DICIONÁRIOS (STREAMING ANTI-OOM)
# ==========================================
def carregar_dicionarios_sob_demanda(caminhos_dicts, uris_alvo):
    kg_map = {}
    if not caminhos_dicts or not uris_alvo:
        return kg_map
        
    print(f"\n📚 Lendo dicionário JSON gigante sob demanda (Streaming Anti-OOM)...")
    print(f"   Alvo: Extrair labels apenas das {len(uris_alvo)} URIs que apareceram no teste.")
    
    for caminho in caminhos_dicts:
        for c in glob.glob(caminho):
            print(f" -> Lendo disco sem carregar na RAM: {os.path.basename(c)}")
            with open(c, 'rb') as f:
                # ijson lê chave por chave e descarta da memória
                for key, value in ijson.kvitems(f, ''):
                    chave_norm = normalizar_uri(key)
                    # Verifica formatos comuns da chave
                    if chave_norm in uris_alvo:
                        kg_map[chave_norm] = value
                    elif f"wd:{key}" in uris_alvo:
                        kg_map[f"wd:{key}"] = value
                    elif f"wdt:{key}" in uris_alvo:
                        kg_map[f"wdt:{key}"] = value
                        
    print(f"✅ {len(kg_map)} labels encontradas no JSON!")
    return kg_map

def formatar_uri_com_label(uri, kg_map):
    dados = kg_map.get(uri, {})
    nome = dados.get("name", "N/A")
    if nome != "N/A":
        return f"{uri} ({nome})"
    return uri

# ==========================================
# 4. GERAÇÃO DO COMPARATIVO
# ==========================================
def gerar_comparativo(arquivos, caminho_dataset, dataset_module, top_x=None, caminhos_dicts=[]):
    if not arquivos:
        print(f"❌ Nenhum log encontrado para os arquivos/padrões fornecidos.")
        return

    gabarito = carregar_gabarito(caminho_dataset, dataset_module) if caminho_dataset else {}
    dados_agrupados = {}
    estrategias = []
    
    # 🌟 PASSADA 1: Coletar URIs Necessárias
    print("\n🔍 PASSADA 1: Varrendo logs para mapear URIs alvo...")
    uris_necessarias_set = set()
    for uris in gabarito.values():
        uris_necessarias_set.update(uris)

    for arquivo in arquivos:
        nome_estrategia = os.path.basename(arquivo).replace(".jsonl", "").replace("log_qualitativo_", "")
        if nome_estrategia not in estrategias: estrategias.append(nome_estrategia)
        k_max = extrair_k_do_caminho(nome_estrategia)
        
        with open(arquivo, 'r', encoding='utf-8') as f:
            for linha in f:
                if not linha.strip(): continue
                try: dados = json.loads(linha)
                except: continue
                
                pergunta = dados.get("pergunta")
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
                
                if cands_brutos and isinstance(cands_brutos[0], list):
                    candidatos_por_mencao = cands_brutos
                else:
                    candidatos_por_mencao = [cands_brutos[i : i + k_max] for i in range(0, len(cands_brutos), k_max)]
                
                cands_flat_bruto = sum(candidatos_por_mencao, [])
                candidatos_set = {normalizar_uri(c) for c in cands_flat_bruto if normalizar_uri(c)}

                top_x_ordenados = []
                if top_x is not None:
                    vistos = set()
                    for sublista_mencao in candidatos_por_mencao:
                        for c in sublista_mencao[:top_x]:
                            u = normalizar_uri(c)
                            if u and u not in vistos:
                                vistos.add(u)
                                top_x_ordenados.append(u)
                                uris_necessarias_set.add(u) # Guarda pro dicionário!

                dados_agrupados[pergunta]["logs"][nome_estrategia] = {
                    "mencoes": mencoes_llm,
                    "candidatos_set": candidatos_set,
                    "top_x_ordenados": top_x_ordenados
                }

    # 🌟 PASSADA 2: Ler JSON gigante em streaming só com as URIs mapeadas
    kg_map = carregar_dicionarios_sob_demanda(caminhos_dicts, uris_necessarias_set)

    # 🌟 PASSADA 3: Gerar Relatório .TXT
    totais_esp = {"recurso": 0, "classe_ontologia": 0, "classe_yago": 0, "propriedade": 0}
    totais_hit = {est: {"recurso": 0, "classe_ontologia": 0, "classe_yago": 0, "propriedade": 0} for est in estrategias}

    arquivo_saida = os.path.join(os.path.dirname(arquivos[0]), "RELATORIO_COMPARATIVO_LOTE.txt")
    print(f"\n⚙️ Escrevendo relatório comparativo final em: {arquivo_saida}")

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

            f_out.write("=" * 100 + "\n")
            f_out.write(f"📝 PERGUNTA: {pergunta}\n")
            f_out.write("=" * 100 + "\n")
            
            f_out.write("🎯 GABARITO OFICIAL:\n")
            for cat, label, icon in [("recurso", "RECURSOS", "🟩"), ("classe_ontologia", "CLASSES (DBO)", "🟪"), ("classe_yago", "CLASSES YAGO", "🟨"), ("propriedade", "PROPRIEDADES", "🟦")]:
                if esp_cat[cat]: 
                    f_out.write(f"  {icon} {label}:\n")
                    for u in esp_cat[cat]:
                        f_out.write(f"      - {formatar_uri_com_label(u, kg_map)}\n")
            f_out.write("\n")

            for est in estrategias:
                if est not in infos["logs"]: continue
                log_est = infos["logs"][est]
                candidatos_set = log_est["candidatos_set"]
                top_x_ordenados = log_est["top_x_ordenados"]

                f_out.write(f"🚀 ESTRATÉGIA: {est}\n")
                f_out.write(f"🤖 EXTRAÇÃO DO LLM: [{', '.join(log_est['mencoes'])}]\n\n")

                if top_x is not None and top_x_ordenados:
                    f_out.write(f"  🏆 TOP {top_x} RECUPERADOS (Por Menção):\n")
                    for i, cand in enumerate(top_x_ordenados, 1):
                        marcador = "✅" if cand in esperadas else "❌"
                        f_out.write(f"     {i}. [{marcador}] {formatar_uri_com_label(cand, kg_map)}\n")
                    f_out.write("\n")

                for cat, label, icon in [
                    ("recurso", "RECURSOS (dbr/wd)", "🟩"), 
                    ("classe_ontologia", "CLASSES (DBO)", "🟪"), 
                    ("classe_yago", "CLASSES YAGO", "🟨"), 
                    ("propriedade", "PROPRIEDADES (dbp/wdt)", "🟦")
                ]:
                    if esp_cat[cat]:
                        hit = esp_cat[cat].intersection(candidatos_set)
                        miss = esp_cat[cat] - candidatos_set
                        recall = (len(hit) / len(esp_cat[cat]) * 100) if esp_cat[cat] else 0.0
                        totais_hit[est][cat] += len(hit)
                        
                        f_out.write(f"  {icon} {label} - Recall: {recall:.1f}%\n")
                        hit_str = [formatar_uri_com_label(u, kg_map) for u in hit]
                        miss_str = [formatar_uri_com_label(u, kg_map) for u in miss]
                        
                        f_out.write(f"     ✅ ACERTOU: {hit_str if hit_str else 'Nenhum'}\n")
                        f_out.write(f"     ❌ ERROU  : {miss_str if miss_str else 'Nenhum'}\n")
                
                f_out.write("-" * 80 + "\n")
            f_out.write("\n\n")

        f_out.write("=" * 100 + "\n")
        f_out.write(f"📈 RESUMO GLOBAL COMPARATIVO ({len(dados_agrupados)} perguntas)\n")
        f_out.write("=" * 100 + "\n\n")

        for cat, label, icon in [
            ("recurso", "RECURSOS (dbr/dbc/wd)", "🟩"), 
            ("classe_ontologia", "CLASSES (dbo)", "🟪"), 
            ("classe_yago", "CLASSES YAGO", "🟨"), 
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
    parser.add_argument("--arquivos", nargs='+', required=True)
    parser.add_argument("--dataset", type=str, required=True)
    parser.add_argument("--dataset_module", type=str, required=True)
    parser.add_argument("--top_x", type=int, default=10)
    parser.add_argument("--dicts", nargs='*', default=[])
    args = parser.parse_args()
    
    lista_arquivos = []
    for caminho in args.arquivos:
        lista_arquivos.extend(glob.glob(caminho))
        
    gerar_comparativo(lista_arquivos, args.dataset, args.dataset_module, args.top_x, args.dicts)