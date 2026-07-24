import json
import os
import argparse
import importlib
import re
from pathlib import Path
from urllib.parse import unquote

from config_2016_10 import RESULTS_DIR


def parse_lista_k(valor):
    if not valor:
        return [1, 3, 5, 8, 10, 20]

    ks = []
    for parte in str(valor).split(","):
        parte = parte.strip()
        if not parte:
            continue
        k = int(parte)
        if k <= 0:
            raise ValueError("Os valores de K precisam ser inteiros positivos.")
        ks.append(k)
    return sorted(set(ks))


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


def normalizar_texto_mencao(texto):
    texto = unquote(str(texto or ""))
    texto = texto.rsplit("/", 1)[-1]
    texto = texto.split(":", 1)[-1]
    texto = texto.replace("_", " ").lower()
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def rotulo_de_uri(uri):
    return normalizar_texto_mencao(uri)


def nomes_extraidos(entidades_geradas):
    nomes = []
    if not isinstance(entidades_geradas, list):
        return nomes

    for entidade in entidades_geradas:
        if isinstance(entidade, dict):
            nome = entidade.get("name", "")
        else:
            nome = entidade
        nome = normalizar_texto_mencao(nome)
        if nome:
            nomes.append(nome)
    return list(dict.fromkeys(nomes))


def mencao_compativel(predita, esperada):
    if not predita or not esperada:
        return False
    return predita == esperada or predita in esperada or esperada in predita


def calcular_metricas_extracao_mencoes(entidades_geradas, uris_esperadas):
    """Proxy de extração: compara nomes gerados com rótulos derivados das URIs gold.

    Os datasets usados pelo runner trazem URIs esperadas, mas não spans/menções gold.
    Por isso, esta métrica avalia se o nome extraído se aproxima do rótulo da URI
    esperada, sem substituir uma anotação manual de menções.
    """
    preditas = nomes_extraidos(entidades_geradas)
    esperadas = [rotulo_de_uri(uri) for uri in uris_esperadas]
    esperadas = list(dict.fromkeys([nome for nome in esperadas if nome]))

    if not preditas and not esperadas:
        return 1.0, 1.0, 1.0, preditas, esperadas
    if not preditas or not esperadas:
        return 0.0, 0.0, 0.0, preditas, esperadas

    preditas_corretas = sum(
        1 for predita in preditas if any(mencao_compativel(predita, esperada) for esperada in esperadas)
    )
    esperadas_cobertas = sum(
        1 for esperada in esperadas if any(mencao_compativel(predita, esperada) for predita in preditas)
    )

    precision = preditas_corretas / len(preditas)
    recall = esperadas_cobertas / len(esperadas)
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1, preditas, esperadas


def ler_log_gerado_na_execucao(caminho_log, posicao_inicial, pergunta):
    caminho_log = Path(caminho_log)
    if not caminho_log.exists():
        return {}

    ultimo_item = {}
    with open(caminho_log, "r", encoding="utf-8") as arquivo:
        arquivo.seek(posicao_inicial)
        for linha in arquivo:
            if not linha.strip():
                continue
            try:
                item = json.loads(linha)
            except json.JSONDecodeError:
                continue
            if item.get("pergunta") == pergunta:
                ultimo_item = item
    return ultimo_item


def extrair_candidatos_do_log(log_item):
    for chave_etapa in ("etapa_2_faiss", "etapa_2_hibrida", "etapa_2_bm25"):
        etapa = log_item.get(chave_etapa, {})
        if not isinstance(etapa, dict):
            continue
        for chave_lista in (
            "lista_candidatos_recuperados",
            "lista_candidatos_faiss_e_bm25",
            "lista_candidatos",
        ):
            candidatos = etapa.get(chave_lista)
            if isinstance(candidatos, list):
                return list(dict.fromkeys(candidatos))
    return []


def calcular_metricas_recuperacao(candidatos, uris_esperadas, valores_k):
    candidatos = list(dict.fromkeys(candidatos or []))
    esperadas = set(uris_esperadas or [])
    metricas = {}

    for k in valores_k:
        top_k = candidatos[:k]
        set_top_k = set(top_k)
        intersecao = set_top_k.intersection(esperadas)

        if not esperadas and not top_k:
            precision = recall = hit = 1.0
        elif not esperadas or not top_k:
            precision = recall = hit = 0.0
        else:
            precision = len(intersecao) / len(top_k)
            recall = len(intersecao) / len(esperadas)
            hit = 1.0 if intersecao else 0.0

        metricas[str(k)] = {
            "precision": precision,
            "recall": recall,
            "hit": hit,
            "acertos": len(intersecao),
            "total_candidatos_avaliados": len(top_k),
            "total_esperadas": len(esperadas),
        }

    return metricas


def avaliar_dataset(caminho_dataset, run_name, metodo_module_str, dataset_module_str, valores_k=None):
    valores_k = valores_k or [1, 3, 5, 8, 10, 20]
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
    soma_prec_ext = soma_rec_ext = soma_f1_ext = 0.0
    somas_recuperacao = {
        str(k): {"precision": 0.0, "recall": 0.0, "hit": 0.0}
        for k in valores_k
    }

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
        
        posicao_log = caminho_log_pipeline.stat().st_size if caminho_log_pipeline.exists() else 0
        log_item_execucao = {}
        try:
            uris_preditas = metodo_el.executar_pipeline(pergunta, recursos)
            uris_preditas = [dataset_adapter.normalizar_uri(u) for u in uris_preditas]
            log_item_execucao = ler_log_gerado_na_execucao(caminho_log_pipeline, posicao_log, pergunta)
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

        etapa_1 = log_item_execucao.get("etapa_1_extracao", {})
        entidades_geradas = etapa_1.get("entidades_geradas", [])
        p_ext, r_ext, f1_ext, mencoes_preditas, mencoes_esperadas = calcular_metricas_extracao_mencoes(
            entidades_geradas,
            uris_esperadas,
        )
        soma_prec_ext += p_ext; soma_rec_ext += r_ext; soma_f1_ext += f1_ext

        candidatos_recuperados = [
            dataset_adapter.normalizar_uri(uri)
            for uri in extrair_candidatos_do_log(log_item_execucao)
        ]
        metricas_recuperacao_k = calcular_metricas_recuperacao(
            candidatos_recuperados,
            uris_esperadas,
            valores_k,
        )
        for k, metricas_k in metricas_recuperacao_k.items():
            somas_recuperacao[k]["precision"] += metricas_k["precision"]
            somas_recuperacao[k]["recall"] += metricas_k["recall"]
            somas_recuperacao[k]["hit"] += metricas_k["hit"]

        resultados_detalhados.append({
            "id": item.get("id", i),
            "pergunta": pergunta,
            "metricas": {
                "geral": {"precision": round(p_geral, 4), "recall": round(r_geral, 4), "f1": round(f1_geral, 4)},
                "entidades": {"precision": round(p_ent, 4), "recall": round(r_ent, 4), "f1": round(f1_ent, 4)},
                "relacoes": {"precision": round(p_rel, 4), "recall": round(r_rel, 4), "f1": round(f1_rel, 4)},
                "extracao_mencoes_proxy": {
                    "precision": round(p_ext, 4),
                    "recall": round(r_ext, 4),
                    "f1": round(f1_ext, 4),
                },
                "recuperacao_candidatos": {
                    f"@{k}": {
                        "precision": round(v["precision"], 4),
                        "recall": round(v["recall"], 4),
                        "hit": round(v["hit"], 4),
                        "acertos": v["acertos"],
                        "total_candidatos_avaliados": v["total_candidatos_avaliados"],
                        "total_esperadas": v["total_esperadas"],
                    }
                    for k, v in metricas_recuperacao_k.items()
                },
            },
            "extracao_mencoes": {
                "mencoes_preditas": mencoes_preditas,
                "mencoes_esperadas_proxy": mencoes_esperadas,
            },
            "candidatos_recuperados": candidatos_recuperados,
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
                    },
                    "extracao_mencoes_proxy": {
                        "precision": round(soma_prec_ext / qtd, 4),
                        "recall": round(soma_rec_ext / qtd, 4),
                        "f1_score": round(soma_f1_ext / qtd, 4),
                        "observacao": (
                            "Proxy calculada comparando nomes extraidos pelo LLM com "
                            "rotulos derivados das URIs esperadas; nao substitui gold "
                            "standard manual de mencoes/spans."
                        )
                    },
                    "recuperacao_candidatos": {
                        f"@{k}": {
                            "precision": round(somas_recuperacao[str(k)]["precision"] / qtd, 4),
                            "recall": round(somas_recuperacao[str(k)]["recall"] / qtd, 4),
                            "hit_rate": round(somas_recuperacao[str(k)]["hit"] / qtd, 4),
                        }
                        for k in valores_k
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
    parser.add_argument(
        "--ks",
        default="1,3,5,8,10,20",
        help="Valores de K para Precision@K, Recall@K e Hit@K. Ex: 1,5,8,10,20",
    )
    args = parser.parse_args()
    
    avaliar_dataset(
        args.dataset_path,
        args.run_name,
        args.method_module,
        args.dataset_module,
        parse_lista_k(args.ks),
    )


if __name__ == "__main__":
    main()
