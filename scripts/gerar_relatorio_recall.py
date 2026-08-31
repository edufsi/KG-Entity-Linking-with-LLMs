import json
import glob
import argparse
import os
import importlib
import sys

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
    
    if uri.startswith("dbr:") or uri.startswith("dbc:"):
        return "recurso"
    elif uri.startswith("yago:"):
        return "classe_yago"
    elif uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper():
        return "classe_ontologia"
    elif uri.startswith("dbp:") or (uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower()):
        return "propriedade"
    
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

    # --- VERIFICAÇÃO DE DEPURAÇÃO CORRIGIDA ---
    yagos_encontrados = 0
    for pergunta, uris_esperadas in gabarito.items():
        for texto in uris_esperadas:
            if "yago:" in texto:
                print(f"🔎 Encontrado YAGO no gabarito: {texto} (Pergunta: {pergunta})")
                yagos_encontrados += 1
                
    print(f"✅ Total de classes YAGO carregadas do gabarito: {yagos_encontrados}")
    # ------------------------------------------

    return gabarito

# ==========================================
# 3. PROCESSAMENTO E RELATÓRIO
# ==========================================
def processar_jsonl_para_txt(padrao_arquivos, caminho_dataset=None, dataset_module=None):
    arquivos = glob.glob(padrao_arquivos)
    if not arquivos:
        print(f"❌ Nenhum arquivo encontrado.")
        return

    gabarito = carregar_gabarito(caminho_dataset, dataset_module) if caminho_dataset else {}

    for arquivo_jsonl in arquivos:
        arquivo_txt = os.path.splitext(arquivo_jsonl)[0] + "_analise_recall.txt"
        
        try:
            t_esp_rec = 0; t_hit_rec = 0
            t_esp_cla = 0; t_hit_cla = 0
            t_esp_pro = 0; t_hit_pro = 0
            t_esp_yag = 0; t_hit_yag = 0
            perguntas_avaliadas = 0

            with open(arquivo_jsonl, 'r', encoding='utf-8') as f_in, \
                 open(arquivo_txt, 'w', encoding='utf-8') as f_out:
                
                for linha in f_in:
                    if not linha.strip(): continue
                    try: dados = json.loads(linha)
                    except json.JSONDecodeError: continue
                        
                    pergunta = dados.get("pergunta", "N/A")
                    if pergunta not in gabarito: continue 
                    
                    esperadas = set(gabarito[pergunta])
                    
                    etapa_1 = dados.get("etapa_1_extracao", {})
                    mencoes_llm = [
                        f"'{e.get('name', '')}'" + (f" (Desc: {e.get('description', '')})" if e.get('description') else "")
                        if isinstance(e, dict) else f"'{e}'"
                        for e in etapa_1.get("entidades_geradas", [])
                    ]

                    etapa_2 = dados.get("etapa_2_faiss", dados.get("etapa_2_bm25", dados.get("etapa_2_hibrida", {})))
                    cands = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                    
                    candidatos_flat = {normalizar_uri(c) for c in (sum(cands, []) if cands and isinstance(cands[0], list) else cands)}

                    esp_rec = {u for u in esperadas if categorizar_uri(u) == "recurso"}
                    esp_cla = {u for u in esperadas if categorizar_uri(u) == "classe_ontologia"}
                    esp_pro = {u for u in esperadas if categorizar_uri(u) == "propriedade"}
                    esp_yag = {u for u in esperadas if categorizar_uri(u) == "classe_yago"}

                    hit_rec = esp_rec.intersection(candidatos_flat); miss_rec = esp_rec - candidatos_flat
                    hit_cla = esp_cla.intersection(candidatos_flat); miss_cla = esp_cla - candidatos_flat
                    hit_pro = esp_pro.intersection(candidatos_flat); miss_pro = esp_pro - candidatos_flat
                    hit_yag = esp_yag.intersection(candidatos_flat); miss_yag = esp_yag - candidatos_flat

                    t_esp_rec += len(esp_rec); t_hit_rec += len(hit_rec)
                    t_esp_cla += len(esp_cla); t_hit_cla += len(hit_cla)
                    t_esp_pro += len(esp_pro); t_hit_pro += len(hit_pro)
                    t_esp_yag += len(esp_yag); t_hit_yag += len(hit_yag)
                    perguntas_avaliadas += 1

                    f_out.write(f"📝 PERGUNTA: {pergunta}\n")
                    f_out.write(f"🤖 EXTRAÇÃO LLM: [{', '.join(mencoes_llm)}]\n\n")
                    
                    if esp_rec:
                        f_out.write(f"🟩 RECURSOS (Instâncias dbr/dbc) - Recall: {(len(hit_rec)/len(esp_rec)*100):.1f}%\n")
                        f_out.write(f"  ✅ ACERTOU: {list(hit_rec) if hit_rec else 'Nenhum'}\n  ❌ ERROU  : {list(miss_rec) if miss_rec else 'Nenhum'}\n\n")
                    
                    if esp_cla:
                        f_out.write(f"🟪 CLASSES (dbo Maiúscula) - Recall: {(len(hit_cla)/len(esp_cla)*100):.1f}%\n")
                        f_out.write(f"  ✅ ACERTOU: {list(hit_cla) if hit_cla else 'Nenhum'}\n  ❌ ERROU  : {list(miss_cla) if miss_cla else 'Nenhum'}\n\n")

                    if esp_yag:
                        f_out.write(f"🟨 CLASSES YAGO - Recall: {(len(hit_yag)/len(esp_yag)*100):.1f}%\n")
                        f_out.write(f"  ✅ ACERTOU: {list(hit_yag) if hit_yag else 'Nenhum'}\n  ❌ ERROU  : {list(miss_yag) if miss_yag else 'Nenhum'}\n\n")

                    if esp_pro:
                        f_out.write(f"🟦 PROPRIEDADES (dbp / dbo Minúscula) - Recall: {(len(hit_pro)/len(esp_pro)*100):.1f}%\n")
                        f_out.write(f"  ✅ ACERTOU: {list(hit_pro) if hit_pro else 'Nenhum'}\n  ❌ ERROU  : {list(miss_pro) if miss_pro else 'Nenhum'}\n\n")

                    f_out.write("-" * 80 + "\n\n")

                f_out.write(f"📈 RESUMO GLOBAL ({perguntas_avaliadas} perguntas)\n")
                if t_esp_rec > 0: f_out.write(f"🟩 RECURSOS (dbr/dbc): {(t_hit_rec/t_esp_rec)*100:.2f}% ({t_hit_rec}/{t_esp_rec})\n")
                if t_esp_cla > 0: f_out.write(f"🟪 CLASSES (dbo): {(t_hit_cla/t_esp_cla)*100:.2f}% ({t_hit_cla}/{t_esp_cla})\n")
                if t_esp_yag > 0: f_out.write(f"🟨 CLASSES YAGO: {(t_hit_yag/t_esp_yag)*100:.2f}% ({t_hit_yag}/{t_esp_yag})\n")
                if t_esp_pro > 0: f_out.write(f"🟦 PROPRIEDADES (dbp/dbo): {(t_hit_pro/t_esp_pro)*100:.2f}% ({t_hit_pro}/{t_esp_pro})\n")

        except Exception as e:
            print(f"  ⚠️ Erro: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("padrao")
    parser.add_argument("--dataset")
    parser.add_argument("--dataset_module")
    args = parser.parse_args()
    processar_jsonl_para_txt(args.padrao, args.dataset, args.dataset_module)