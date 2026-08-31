import json
import glob
import argparse
import os
import importlib
import sys

# Garante que o Python consiga importar a pasta 'src'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E CATEGORIZAÇÃO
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
        
    uri = uri.strip()

    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:"]:
        return ""
        
    return uri

def categorizar_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("dbr:") or uri.startswith("dbc:"): return "recurso"
    elif uri.startswith("yago:"): return "classe_yago"
    elif uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper(): return "classe_ontologia"
    elif uri.startswith("dbp:") or (uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()): return "propriedade"
    return "outro"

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
        for item in adapter.carregar_dataset(caminho_dataset):
            gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item.get("uris_esperadas", [])]
    else:
        with open(caminho_dataset, 'r', encoding='utf-8') as f:
            dados = json.load(f)
            for item in dados:
                pergunta = item.get("question", item.get("pergunta", ""))
                uris = item.get("target_uris", item.get("uris_esperadas", []))
                gabarito[pergunta] = [normalizar_uri(u) for u in uris]
    return gabarito

# ==========================================
# 3. GERAÇÃO DO COMPARATIVO
# ==========================================
def gerar_comparativo(arquivos, caminho_dataset, dataset_module):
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
        
        with open(arquivo, 'r', encoding='utf-8') as f:
            for linha in f:
                if not linha.strip(): continue
                try: dados = json.loads(linha)
                except: continue
                
                pergunta = dados.get("pergunta")
                if not pergunta or pergunta not in gabarito: continue
                
                if pergunta not in dados_agrupados:
                    dados_agrupados[pergunta] = {"gabarito": gabarito[pergunta], "logs": {}}
                
                # Extrações LLM
                etapa_1 = dados.get("etapa_1_extracao", {})
                mencoes_llm = [
                    f"'{e.get('name', '')}'" + (f" (Desc: {e.get('description', '')})" if e.get('description') else "")
                    if isinstance(e, dict) else f"'{e}'"
                    for e in etapa_1.get("entidades_geradas", [])
                ]
                
                # Candidatos FAISS/BM25
                etapa_2 = dados.get("etapa_2_faiss", dados.get("etapa_2_bm25", dados.get("etapa_2_hibrida", {})))
                cands = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                candidatos_flat = {normalizar_uri(c) for c in (sum(cands, []) if cands and isinstance(cands[0], list) else cands)}

                dados_agrupados[pergunta]["logs"][nome_estrategia] = {
                    "mencoes": mencoes_llm,
                    "candidatos": candidatos_flat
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

            # PRE-PROCESSAMENTO: Detectar Divergência
            resultados_por_estrategia = []
            
            for est in estrategias:
                if est not in infos["logs"]: continue
                candidatos_est = infos["logs"][est]["candidatos"]
                resultado_est = {"hits": set(), "misses": set()}
                
                for cat in ["recurso", "classe_ontologia", "classe_yago", "propriedade"]:
                    if esp_cat[cat]:
                        hit = esp_cat[cat].intersection(candidatos_est)
                        miss = esp_cat[cat] - candidatos_est
                        resultado_est["hits"].update(hit)
                        resultado_est["misses"].update(miss)
                resultados_por_estrategia.append(resultado_est)

            # Verifica se todas as estratégias tiveram exatamente as mesmas URIs acertadas/erradas
            teve_divergencia = False
            if len(resultados_por_estrategia) > 1:
                primeiro = resultados_por_estrategia[0]
                for outro in resultados_por_estrategia[1:]:
                    if primeiro["hits"] != outro["hits"] or primeiro["misses"] != outro["misses"]:
                        teve_divergencia = True
                        break

            f_out.write("=" * 100 + "\n")
            if teve_divergencia:
                f_out.write(f"🔥 [DIVERGÊNCIA DETECTADA]\n")
            else:
                f_out.write(f"⚖️ [RESULTADO UNÂNIME]\n")
            
            f_out.write(f"📝 PERGUNTA: {pergunta}\n")
            f_out.write("=" * 100 + "\n")
            
            f_out.write("🎯 GABARITO OFICIAL:\n")
            if esp_cat["recurso"]: f_out.write(f"  🟩 RECURSOS: {list(esp_cat['recurso'])}\n")
            if esp_cat["classe_ontologia"]: f_out.write(f"  🟪 CLASSES (DBO): {list(esp_cat['classe_ontologia'])}\n")
            if esp_cat["classe_yago"]: f_out.write(f"  🟨 CLASSES YAGO: {list(esp_cat['classe_yago'])}\n")
            if esp_cat["propriedade"]: f_out.write(f"  🟦 PROPRIEDADES: {list(esp_cat['propriedade'])}\n")
            f_out.write("\n")

            # Itera sobre cada estratégia para gerar a escrita final
            for est in estrategias:
                if est not in infos["logs"]: continue
                log_est = infos["logs"][est]
                candidatos = log_est["candidatos"]

                f_out.write(f"🚀 ESTRATÉGIA: {est}\n")
                f_out.write(f"🤖 EXTRAÇÃO: [{', '.join(log_est['mencoes'])}]\n\n")

                for cat, label, icon in [
                    ("recurso", "RECURSOS", "🟩"), 
                    ("classe_ontologia", "CLASSES (DBO)", "🟪"), 
                    ("classe_yago", "CLASSES YAGO", "🟨"), 
                    ("propriedade", "PROPRIEDADES", "🟦")
                ]:
                    if esp_cat[cat]:
                        hit = esp_cat[cat].intersection(candidatos)
                        miss = esp_cat[cat] - candidatos
                        recall = (len(hit) / len(esp_cat[cat]) * 100) if esp_cat[cat] else 0.0
                        totais_hit[est][cat] += len(hit)
                        
                        f_out.write(f"  {icon} {label} - Recall: {recall:.1f}%\n")
                        f_out.write(f"     ✅ ACERTOU: {list(hit) if hit else 'Nenhum'}\n")
                        f_out.write(f"     ❌ ERROU  : {list(miss) if miss else 'Nenhum'}\n")
                
                f_out.write("-" * 80 + "\n")
            f_out.write("\n\n")

        # 3. Resumo Global Comparativo
        f_out.write("=" * 100 + "\n")
        f_out.write(f"📈 RESUMO GLOBAL COMPARATIVO ({len(dados_agrupados)} perguntas)\n")
        f_out.write("=" * 100 + "\n\n")

        for cat, label, icon in [
            ("recurso", "RECURSOS (dbr/dbc)", "🟩"), 
            ("classe_ontologia", "CLASSES (dbo)", "🟪"), 
            ("classe_yago", "CLASSES YAGO", "🟨"), 
            ("propriedade", "PROPRIEDADES (dbp/dbo)", "🟦")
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
    args = parser.parse_args()
    
    lista_arquivos = []
    for caminho in args.arquivos:
        lista_arquivos.extend(glob.glob(caminho))
        
    gerar_comparativo(lista_arquivos, args.dataset, args.dataset_module)