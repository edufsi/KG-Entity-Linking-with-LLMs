import json
import time

# IMPORTA O SEU PIPELINE (Troque 'meu_pipeline' pelo nome real do seu arquivo .py)
import pipeline_recuperacao_do_artigo_apenas_json as meu_pipeline 

def normalizar_uri(uri):
    """
    O LC-QuAD usa URIs completas, o pipeline usa prefixos.
    Esta função padroniza tudo para os prefixos curtos para a matemática funcionar.
    """
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    
    # Ignoramos URIs de tipagem estrita do W3C que não são o foco da extração
    if "http://www.w3.org/1999/02/22-rdf-syntax-ns#type" in uri:
        return "rdf:type"
        
    return uri.strip()

def calcular_metricas(preditas, esperadas):
    """Calcula Precision e Recall para conjuntos de dados."""
    set_pred = set(preditas)
    set_esp = set(esperadas)
    
    intersecao = set_pred.intersection(set_esp)
    
    precision = len(intersecao) / len(set_pred) if len(set_pred) > 0 else 0.0
    recall = len(intersecao) / len(set_esp) if len(set_esp) > 0 else 0.0
    
    return precision, recall

def rodar_avaliacao(caminho_dataset, caminho_saida):
    print(f"📖 Carregando dataset de {caminho_dataset}...")
    with open(caminho_dataset, 'r', encoding='utf-8') as f:
        dataset = json.load(f)
        
    # Carrega os modelos pesados UMA ÚNICA VEZ
    recursos = meu_pipeline.carregar_recursos()
    
    resultados_detalhados = []
    soma_precision = 0.0
    soma_recall = 0.0
    total_perguntas = len(dataset)
    
    print(f"🚀 Iniciando avaliação de {total_perguntas} perguntas...\n")
    tempo_inicio = time.time()
    
    for i, item in enumerate(dataset):
        id_pergunta = item.get("id", str(i))
        pergunta = item["question"]
        
        # 1. Prepara o gabarito (Normalizando as URIs do dataset)
        esperadas_brutas = item["target_uris"]
        uris_esperadas = [normalizar_uri(uri) for uri in esperadas_brutas]
        
        print(f"[{i+1}/{total_perguntas}] Processando: {pergunta}")
        
        # 2. Executa a predição
        try:
            uris_preditas = meu_pipeline.executar_pipeline(pergunta, recursos)
        except Exception as e:
            print(f"   ❌ Erro ao executar pipeline: {e}")
            uris_preditas = [] # Penaliza com zero se o código falhar
            
        # 3. Calcula as métricas
        precision, recall = calcular_metricas(uris_preditas, uris_esperadas)
        
        soma_precision += precision
        soma_recall += recall
        
        # 4. Guarda o registro detalhado
        resultados_detalhados.append({
            "id": id_pergunta,
            "pergunta": pergunta,
            "metricas": {
                "precision": round(precision, 4),
                "recall": round(recall, 4)
            },
            "uris_preditas": uris_preditas,
            "uris_esperadas": uris_esperadas
        })
        
        print(f"   -> Precision: {precision:.2f} | Recall: {recall:.2f}")

        # ==========================================
        # 5. SALVAMENTO CONTÍNUO (A cada iteração)
        # ==========================================
        perguntas_avaliadas = i + 1
        macro_precision = soma_precision / perguntas_avaliadas
        macro_recall = soma_recall / perguntas_avaliadas
        
        if macro_precision + macro_recall > 0:
            f1_score = 2 * (macro_precision * macro_recall) / (macro_precision + macro_recall)
        else:
            f1_score = 0.0

        relatorio_parcial = {
            "resumo": {
                "total_perguntas_avaliadas": perguntas_avaliadas,
                "progresso": f"{perguntas_avaliadas}/{total_perguntas}",
                "tempo_execucao_segundos": round(time.time() - tempo_inicio, 2),
                "macro_precision": round(macro_precision, 4),
                "macro_recall": round(macro_recall, 4),
                "f1_score": round(f1_score, 4)
            },
            "detalhes": resultados_detalhados
        }

        # Sobrescreve o arquivo com o estado atual. Isso garante um JSON sempre válido!
        with open(caminho_saida, 'w', encoding='utf-8') as f:
            json.dump(relatorio_parcial, f, indent=4, ensure_ascii=False)

    print("\n" + "="*40)
    print("📊 AVALIAÇÃO CONCLUÍDA!")
    print(f"Precision Média: {macro_precision:.4f}")
    print(f"Recall Médio:    {macro_recall:.4f}")
    print(f"F1-Score:        {f1_score:.4f}")
    print(f"Resultados salvos em: {caminho_saida}")
    print("="*40)


# --- EXECUÇÃO ---
if __name__ == "__main__":
    # Adapte os nomes dos arquivos conforme necessário
    ARQUIVO_DATASET = "lcquad-uris-test-purgado_local.json"
    ARQUIVO_RESULTADOS = "avaliacao_pipeline_recuperacao_simples_gemma_12b.json"
    
    rodar_avaliacao(ARQUIVO_DATASET, ARQUIVO_RESULTADOS)