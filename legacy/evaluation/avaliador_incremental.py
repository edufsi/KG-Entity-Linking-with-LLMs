import csv
import json
import re
import time
import os
import sys
import argparse

# Pega o caminho absoluto da pasta raiz
caminho_raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if caminho_raiz not in sys.path:
    sys.path.append(caminho_raiz)

import importlib


# ==========================================
# FUNÇÕES AUXILIARES
# ==========================================


def extrair_sparql(item):
    """Busca a query SPARQL em todas as chaves padrão do LC-QuAD."""
    chaves_possiveis = ["sparql_query", "query", "sparql", "sparql_dbpedia18"]
    for chave in chaves_possiveis:
        if chave in item and item[chave]:
            # Às vezes 'query' é um dict {"sparql": "..."}
            if isinstance(item[chave], dict) and "sparql" in item[chave]:
                return str(item[chave]["sparql"])
            elif isinstance(item[chave], str):
                return str(item[chave])
    return ""


def limpar_uri(uri):
    uri = uri.strip('<>') 
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://www.w3.org/1999/02/22-rdf-syntax-ns#type", "rdf:type")
    uri = uri.replace("http://www.w3.org/2000/01/rdf-schema#type", "rdfs:type")
    return uri

def processar_query_para_t5(query_sparql):
    if not query_sparql: return ""
    var_resposta = None
    is_ask = False
    is_count = False

    # 1. Identifica o tipo de query
    if re.search(r'\bASK\b', query_sparql, re.IGNORECASE):
        is_ask = True
    else:
        match_select = re.search(r'SELECT\s+(?:DISTINCT\s+)?(?:COUNT\s*\(\s*)?(\?[a-zA-Z0-9_]+)', query_sparql, re.IGNORECASE)
        if match_select:
            var_resposta = match_select.group(1)
            if re.search(r'COUNT\s*\(', query_sparql, re.IGNORECASE):
                is_count = True
        else:
            return ""

    query_normalizada = query_sparql
    
    # 2. Substituição segura de variáveis
    if var_resposta:
        todas_variaveis = re.findall(r'\?[a-zA-Z0-9_]+', query_sparql)
        variaveis_unicas = list(dict.fromkeys(todas_variaveis))
        
        mapa_variaveis = {}
        contador_var = 1
        
        for var in variaveis_unicas:
            if var == var_resposta: mapa_variaveis[var] = "[ANS]"
            else:
                mapa_variaveis[var] = f"[VAR{contador_var}]"
                contador_var += 1
                
        for var_original, var_nova in mapa_variaveis.items():
            # CORREÇÃO 1: re.escape protege o "?" real da variável.
            # (?!\w) garante que se temos "?uri" e "?uri2", o código não substitua errado.
            query_normalizada = re.sub(re.escape(var_original) + r'(?!\w)', var_nova, query_normalizada)

    # CORREÇÃO 4: Removemos o "?" do (.*?) para abraçar chaves aninhadas sem cortar a query.
    match_where = re.search(r'WHERE\s*{(.*)}', query_normalizada, re.IGNORECASE | re.DOTALL)
    if not match_where: return ""
    
    where_clause = match_where.group(1).strip()
    
    # CORREÇÃO 2: Padrão Elemento turbinado! 
    # Agora ele aceita: <URIs>, [Variaveis], "Literais"@lang e prefixos:dbr
    padrao_elem = r'(<[^>]+>|\[[A-Z0-9]+\]|"[^"]+"[^\s]*|(?:dbr|dbo|dbp|rdf|rdfs):[^\s]+)'
    padrao_triplo = padrao_elem + r'\s+' + padrao_elem + r'\s+' + padrao_elem
    
    triplos = re.findall(padrao_triplo, where_clause)
    
    caminhos = []
    for s, p, o in triplos:
        # CORREÇÃO 3: Tira os pontos finais e chaves que podem ter grudado no final do Objeto
        s_limpo = limpar_uri(s).rstrip('. }')
        p_limpo = limpar_uri(p).rstrip('. }')
        o_limpo = limpar_uri(o).rstrip('. }')
        
        caminhos.append(f"{s_limpo} >> {p_limpo} >> {o_limpo}")
        
    if not caminhos: return ""
        
    caminhos.sort()
    target_text = " [SEP] ".join(caminhos)
    
    if is_ask: target_text = f"ASK >> {target_text}"
    elif is_count: target_text = f"COUNT >> {target_text}"
        
    return target_text

def normalizar_uri(uri):
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    if "http://www.w3.org/1999/02/22-rdf-syntax-ns#type" in uri: return "rdf:type"
    return uri.strip()

def calcular_metricas(preditas, esperadas):
    set_pred = set(preditas)
    set_esp = set(esperadas)
    intersecao = set_pred.intersection(set_esp)
    precision = len(intersecao) / len(set_pred) if len(set_pred) > 0 else 0.0
    recall = len(intersecao) / len(set_esp) if len(set_esp) > 0 else 0.0
    return precision, recall

def eh_entidade_ou_classe(uri):
    if uri.startswith("dbr:"): return True
    if uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper(): return True
    return False

def eh_relacao_ou_propriedade(uri):
    if uri.startswith("dbp:") or uri.startswith("rdf:"): return True
    if uri.startswith("dbo:") and len(uri) > 4 and uri[4].islower(): return True
    return False

# ==========================================
# FUNÇÃO PRINCIPAL
# ==========================================
def rodar_avaliacao(caminho_dataset, caminho_saida, pipeline_module_str, gerar_datasets=True, is_train=False):

    # === A MÁGICA DA IMPORTAÇÃO DINÂMICA ===
    print(f"🔌 Carregando pipeline dinamicamente: {pipeline_module_str}")
    meu_pipeline = importlib.import_module(pipeline_module_str)


    print(f"📖 Carregando dataset de {caminho_dataset}...")
    with open(caminho_dataset, 'r', encoding='utf-8') as f:
        dataset = json.load(f)
        
    recursos = meu_pipeline.carregar_recursos()
    resultados_detalhados = []
    
    soma_prec_geral = soma_rec_geral = 0.0
    soma_prec_ent = soma_rec_ent = 0.0
    soma_prec_rel = soma_rec_rel = 0.0
    
    total_perguntas = len(dataset)
    dataset_t5_fine_tuning = []
    dataset_llm_leve = []

    print(f"🚀 Iniciando avaliação de {total_perguntas} perguntas...\n")
    tempo_inicio = time.time()
    
    for i, item in enumerate(dataset):
        id_pergunta = item.get("id", str(i))
        pergunta = item["question"]
        
        uris_esperadas = [normalizar_uri(uri) for uri in item.get("target_uris", [])]
        esp_entidades = [uri for uri in uris_esperadas if eh_entidade_ou_classe(uri)]
        esp_relacoes = [uri for uri in uris_esperadas if eh_relacao_ou_propriedade(uri)]
        
        print(f"[{i+1}/{total_perguntas}] Processando: {pergunta}")
        
        try:
            uris_preditas = meu_pipeline.executar_pipeline(pergunta, recursos)
        except Exception as e:
            print(f"   ❌ Erro ao executar pipeline: {e}")
            uris_preditas = [] 
            
        pred_entidades = [uri for uri in uris_preditas if eh_entidade_ou_classe(uri)]
        pred_relacoes = [uri for uri in uris_preditas if eh_relacao_ou_propriedade(uri)]
            
        prec_geral, rec_geral = calcular_metricas(uris_preditas, uris_esperadas)
        soma_prec_geral += prec_geral; soma_rec_geral += rec_geral
        
        prec_ent, rec_ent = calcular_metricas(pred_entidades, esp_entidades)
        if not esp_entidades and not pred_entidades: prec_ent, rec_ent = 1.0, 1.0
        elif not esp_entidades and pred_entidades: prec_ent, rec_ent = 0.0, 0.0
        soma_prec_ent += prec_ent; soma_rec_ent += rec_ent
        
        prec_rel, rec_rel = calcular_metricas(pred_relacoes, esp_relacoes)
        if not esp_relacoes and not pred_relacoes: prec_rel, rec_rel = 1.0, 1.0
        elif not esp_relacoes and pred_relacoes: prec_rel, rec_rel = 0.0, 0.0
        soma_prec_rel += prec_rel; soma_rec_rel += rec_rel
        
        resultados_detalhados.append({
            "id": id_pergunta,
            "pergunta": pergunta,
            "metricas_gerais": {"precision": round(prec_geral, 4), "recall": round(rec_geral, 4)},
            "metricas_entidades": {"precision": round(prec_ent, 4), "recall": round(rec_ent, 4)},
            "metricas_relacoes": {"precision": round(prec_rel, 4), "recall": round(rec_rel, 4)},
            "uris_preditas": uris_preditas,
            "uris_esperadas": uris_esperadas
        })

        # ==========================================
        # GERAÇÃO DE DATASETS (T5 e GEMMA)
        # ==========================================
        if gerar_datasets:
            # 1. Extração robusta da query crua
            query_bruta = extrair_sparql(item)
            
            # 2. Tenta gerar o Path linearizado para o T5
            target_path_t5 = processar_query_para_t5(query_bruta)
            
            # MÁGICA DO TEACHER FORCING
            if is_train:
                # No treino, garante que o gabarito de entidades está no meio do lixo recuperado
                entidades_finais = list(set(uris_preditas + esp_entidades))
            else:
                # No teste, o modelo se vira APENAS com o que o pipeline recuperou
                entidades_finais = uris_preditas
                
            str_entidades_recuperadas = ", ".join(entidades_finais) if entidades_finais else "None"
            
            # --- DATASET T5 ---
            # O T5 só é salvo se a query conseguir ser convertida para PATH
            if target_path_t5:
                input_text = f"translate question to a graph pattern: {pergunta} | Entities possibly involved: {str_entidades_recuperadas}"
                dataset_t5_fine_tuning.append([input_text, target_path_t5])
            
            # --- DATASET GEMMA ---
            # O Gemma SEMPRE é salvo, pois ele precisa do SPARQL cru (mesmo que complexo)
            # Salvando com as chaves EM PORTUGUÊS que o script do Gemma espera!
            dataset_llm_leve.append({
                "id": id_pergunta,
                "pergunta": pergunta,
                "uris_preditas": entidades_finais, 
                "sparql_esperado": query_bruta
            })

        perguntas_avaliadas = i + 1
        
        # Macros para Log
        macro_prec_geral = soma_prec_geral / perguntas_avaliadas
        macro_rec_geral = soma_rec_geral / perguntas_avaliadas

        macro_prec_entidades = soma_prec_ent / perguntas_avaliadas
        macro_rec_entidades = soma_rec_ent / perguntas_avaliadas

        f1_geral = 2 * (macro_prec_geral * macro_rec_geral) / (macro_prec_geral + macro_rec_geral) if (macro_prec_geral + macro_rec_geral) > 0 else 0.0
        f1_entidades = 2 * (macro_prec_entidades * macro_rec_entidades) / (macro_prec_entidades + macro_rec_entidades) if (macro_prec_entidades + macro_rec_entidades) > 0 else 0.0

        relatorio_parcial = {
            "resumo": {
                "total_perguntas_avaliadas": perguntas_avaliadas,
                "f1_score": round(f1_geral, 4),
                "prec_entidades": round(macro_prec_entidades, 4),
                "rec_entidades": round(macro_rec_entidades, 4),
                "f1_entidades": round(f1_entidades, 4)
            },
            "detalhes": resultados_detalhados
        }

        # Salva o progresso JSON da Avaliação Padrão
        with open(caminho_saida, 'w', encoding='utf-8') as f:
            json.dump(relatorio_parcial, f, indent=4, ensure_ascii=False)

    print("\n" + "="*40)
    print("📊 AVALIAÇÃO CONCLUÍDA!")
    print(f"F1 Geral Final: {f1_geral:.4f}")
    print("="*40)

    # ==========================================
    # SALVAR ARQUIVOS DE DATASET (SE SOLICITADO)
    # ==========================================
    if gerar_datasets:
        # Pega o nome base para gerar os arquivos derivados
        nome_base = caminho_saida.rsplit('.json', 1)[0]
        
        caminho_csv_t5 = f"{nome_base}_T5.csv"
        with open(caminho_csv_t5, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['input_text', 'target_text'])
            writer.writerows(dataset_t5_fine_tuning)
        print(f"✅ Dataset T5 salvo em: {caminho_csv_t5}")

        caminho_json_llm = f"{nome_base}_LLM_leve.json"
        with open(caminho_json_llm, 'w', encoding='utf-8') as f:
            json.dump(dataset_llm_leve, f, indent=4, ensure_ascii=False)
        print(f"✅ Dataset LLM Leve salvo em: {caminho_json_llm}")

if __name__ == "__main__":
    # --- CONFIGURAÇÃO DO ARGPARSE PARA ORQUESTRAÇÃO ---
    parser = argparse.ArgumentParser(description="Avaliador Incremental e Gerador de Datasets")
    
    parser.add_argument("--input", type=str, required=True, help="Caminho para o dataset de entrada (Ex: qald_train.json)")
    parser.add_argument("--output", type=str, required=True, help="Caminho para o JSON de resultados da avaliação")
    
    parser.add_argument("--skip_datasets", action="store_true", help="Pula a geração dos arquivos .csv e .json extras para os modelos")
    parser.add_argument("--is_train", action="store_true", help="Injeta o gabarito nas entidades recuperadas (Teacher Forcing). USE APENAS NO TREINO!")

    parser.add_argument("--pipeline_module", type=str, required=True, help="Caminho do módulo (Ex: pipelines.pipeline_recuperacao_dbo_sem_normalizacao)")


    args = parser.parse_args()

    # Se --skip_datasets foi passado, gerar_datasets = False
    gerar = not args.skip_datasets
    
    rodar_avaliacao(args.input, args.output, args.pipeline_module, gerar_datasets=gerar, is_train=args.is_train)