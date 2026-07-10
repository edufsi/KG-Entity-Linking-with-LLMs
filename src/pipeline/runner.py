import json
import os
import argparse
import importlib

from config import RESULTS_DIR

def calcular_metricas(preditas, esperadas):
    """Matemática universal (imutável independente do dataset)"""
    set_pred = set(preditas)
    set_esp = set(esperadas)
    
    if not set_esp and not set_pred: return 1.0, 1.0, 1.0
    if not set_esp or not set_pred: return 0.0, 0.0, 0.0

    intersecao = set_pred.intersection(set_esp)
    precision = len(intersecao) / len(set_pred)
    recall = len(intersecao) / len(set_esp)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1

def avaliar_dataset(caminho_dataset, run_name, metodo_module_str, dataset_module_str):
    print(f"Carregando Metodo: {metodo_module_str}")
    print(f"Carregando Adaptador de Dataset: {dataset_module_str}")
    
    # 1. Criação do ambiente isolado do experimento
    dir_experimento = RESULTS_DIR / run_name
    os.makedirs(dir_experimento, exist_ok=True)
    caminho_saida_metricas = dir_experimento / "metricas.json"
    caminho_log_pipeline = dir_experimento / "log_pipeline.jsonl"
    
    metodo_el = importlib.import_module(metodo_module_str)
    dataset_adapter = importlib.import_module(dataset_module_str)
    
    # 2. Carregamento de Recursos e Configurações
    recursos = metodo_el.carregar_recursos() if hasattr(metodo_el, 'carregar_recursos') else {}
    if recursos is None:
        recursos = {}
        
    # Injeta onde o pipeline deve salvar seu próprio log qualitativo
    recursos["arquivo_log_atual"] = caminho_log_pipeline
    
    # Busca as informações de identidade do pipeline
    config_pipeline = metodo_el.describe_myself() if hasattr(metodo_el, 'describe_myself') else {"aviso": "Método não possui describe_myself()"}

    # 3. Leitura e formatação do Dataset
    dataset_formatado = dataset_adapter.carregar_dataset(caminho_dataset)

    resultados_detalhados = []
    soma_f1_geral = soma_prec_geral = soma_rec_geral = 0.0
    soma_f1_ent = soma_prec_ent = soma_rec_ent = 0.0
    soma_f1_rel = soma_prec_rel = soma_rec_rel = 0.0

    total = len(dataset_formatado)
    if total == 0:
        raise ValueError(
            f"Dataset vazio após adaptação: {caminho_dataset}. "
            "Verifique o arquivo e o adaptador informado."
        )

    print(f"Iniciando avaliacao de {total} perguntas na pasta '{dir_experimento}'...\n")
    
    for i, item in enumerate(dataset_formatado):
        pergunta = item["pergunta"]
        uris_esperadas = item["uris_esperadas"] 
        
        esp_entidades = [u for u in uris_esperadas if dataset_adapter.eh_entidade(u)]
        esp_relacoes = [u for u in uris_esperadas if dataset_adapter.eh_relacao(u)]
        
        try:
            uris_preditas = metodo_el.executar_pipeline(pergunta, recursos)
            uris_preditas = [dataset_adapter.normalizar_uri(u) for u in uris_preditas]
        except Exception as e:
            item_id = item.get("id", i)
            print(f"   Erro na pergunta {item_id}: {e}")
            uris_preditas = []
            
        pred_entidades = [u for u in uris_preditas if dataset_adapter.eh_entidade(u)]
        pred_relacoes = [u for u in uris_preditas if dataset_adapter.eh_relacao(u)]
        
        p_geral, r_geral, f1_geral = calcular_metricas(uris_preditas, uris_esperadas)
        p_ent, r_ent, f1_ent = calcular_metricas(pred_entidades, esp_entidades)
        p_rel, r_rel, f1_rel = calcular_metricas(pred_relacoes, esp_relacoes)
        
        soma_prec_geral += p_geral; soma_rec_geral += r_geral; soma_f1_geral += f1_geral
        soma_prec_ent += p_ent; soma_rec_ent += r_ent; soma_f1_ent += f1_ent
        soma_prec_rel += p_rel; soma_rec_rel += r_rel; soma_f1_rel += f1_rel

        resultados_detalhados.append({
            "id": item.get("id", i),
            "pergunta": pergunta,
            "metricas": {
                "geral": {"precision": round(p_geral, 4), "recall": round(r_geral, 4), "f1": round(f1_geral, 4)},
                "entidades": {"precision": round(p_ent, 4), "recall": round(r_ent, 4), "f1": round(f1_ent, 4)},
                "relacoes": {"precision": round(p_rel, 4), "recall": round(r_rel, 4), "f1": round(f1_rel, 4)}
            },
            "uris_preditas": uris_preditas,
            "uris_esperadas": uris_esperadas
        })

        print(f"[{i+1}/{total}] F1: {f1_geral:.2f} | {pergunta}")

        # 4. Salvamento Incremental do Relatório de Métricas
        if (i + 1) % 50 == 0 or (i + 1) == total:
            qtd = i + 1
            relatorio = {
                "configuracoes_experimento": {
                    "run_name": run_name,
                    "dataset": caminho_dataset,
                    "adaptador_usado": dataset_module_str,
                    "metodo_usado": metodo_module_str,
                    "total_avaliado": qtd,
                    "identidade_pipeline": config_pipeline  # Injetando as configurações do pipeline aqui!
                },
                "resultados_finais_MACRO": {
                    "geral": {
                        "precision": round(soma_prec_geral / qtd, 4),
                        "recall": round(soma_rec_geral / qtd, 4),
                        "f1_score": round(soma_f1_geral / qtd, 4)
                    },
                    "entidades": {
                        "precision": round(soma_prec_ent / qtd, 4),
                        "recall": round(soma_rec_ent / qtd, 4),
                        "f1_score": round(soma_f1_ent / qtd, 4)
                    },
                    "relacoes": {
                        "precision": round(soma_prec_rel / qtd, 4),
                        "recall": round(soma_rec_rel / qtd, 4),
                        "f1_score": round(soma_f1_rel / qtd, 4)
                    }
                },
                "detalhamento_por_pergunta": resultados_detalhados
            }
                
            with open(caminho_saida_metricas, 'w', encoding='utf-8') as f_out:
                json.dump(relatorio, f_out, indent=4, ensure_ascii=False)

    print("\n" + "="*40)
    print("AVALIACAO CONCLUIDA!")
    print(f"Média Final F1 (Geral): {soma_f1_geral / total:.4f}")
    print(f"Resultados salvos em: {dir_experimento}/")
    print("="*40)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset_path", required=True, help="Caminho do arquivo de dataset")
    parser.add_argument("--dataset_module", required=True, help="Ex: src.adapters.lcquad ou src.adapters.qald9")
    parser.add_argument("--method_module", required=True, help="Ex: src.methods.falcon ou src.methods.llm_faiss")
    parser.add_argument("--run_name", required=True, help="Nome da pasta para salvar os resultados isolados")
    args = parser.parse_args()
    
    avaliar_dataset(args.dataset_path, args.run_name, args.method_module, args.dataset_module)


if __name__ == "__main__":
    main()
