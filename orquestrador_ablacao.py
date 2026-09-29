import os
import subprocess
import argparse

# ==========================================
# 1. MAPEAMENTO DE DATASETS E ÍNDICES
# ==========================================
MAPEAMENTO_DATASETS = {
    "qald9": {
        "path": "datasets/qald9/qald-9-test-multilingual.json",
        "module": "src.adapters.qald9",
        "faiss_completo": "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_faiss.faiss",
        "faiss_nomes": "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_nomes_faiss.faiss",
        "bm25_completo": "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_index.bm25",
        "bm25_nomes": "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities_index_nomes.bm25",
        "dict_path": "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo_entities.json"
    },
    "lcquad2": {
        "path": "datasets/lcquad2/test_lcquad2.json", 
        "module": "src.adapters.lcquad2",
        "faiss_completo": "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_384_entities_faiss.faiss",
        "faiss_nomes": "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_384_entities_nomes_faiss.faiss",
        "bm25_completo": "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_384_entities_index.bm25",
        "bm25_nomes": "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_384_entities_index_nomes.bm25",
        "dict_path": "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_384_entities.json"
    },
    "lcquad": {
        "path": "data/raw/lcquad-uris-test-data.json",   
        "module": "src.adapters.lcquad",
        "faiss_completo": "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_faiss.faiss",
        "faiss_nomes": "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_nomes_faiss.faiss",
        "bm25_completo": "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_index.bm25",
        "bm25_nomes": "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_index_nomes.bm25",
        "dict_path": "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities.json"
    }
}

# ==========================================
# 2. LISTA EXPLÍCITA DE EXECUÇÕES (AJUSTE AQUI)
# ==========================================
# Aqui você tem controle total. Adicione ou remova os dicionários conforme precisar rodar.
# Ao mudar a 'pasta_saida' (ex: colocando um "_1" ou "_v2" no final), ele ignora o cache antigo.

CONFIGURACOES_PARA_RODAR = [

    # LCQUAD

    {
        "dataset": "lcquad",
        "extracao": "sem_descricao",
        "modelo": "gemma3:12b",
        "pasta_saida": "ablacao_K50_lcquad_sem_descricao_zero_shot_v2"
    },

    {
        "dataset": "lcquad",
        "extracao": "com_descricao",
        "modelo": "gemma3:12b",
        "pasta_saida": "ablacao_K50_lcquad_com_descricao_zero_shot_v2"
    },


    {
        "dataset": "lcquad",
        "extracao": "sem_descricao",
        "modelo": "mistral-nemo",
        "pasta_saida": "ablacao_K50_lcquad_sem_descricao_mistral_zero_shot_v2"
    },

    {
        "dataset": "lcquad",
        "extracao": "com_descricao",
        "modelo": "mistral-nemo",
        "pasta_saida": "ablacao_K50_lcquad_com_descricao_mistral_zero_shot_v2"
    },

    # QALD9

    {
        "dataset": "qald9",
        "extracao": "sem_descricao",
        "modelo": "gemma3:12b",
        "pasta_saida": "ablacao_K50_qald9_sem_descricao_zero_shot_v2"
    },

    {
        "dataset": "qald9",
        "extracao": "com_descricao",
        "modelo": "gemma3:12b",
        "pasta_saida": "ablacao_K50_qald9_com_descricao_zero_shot_v2"
    },


    {
        "dataset": "qald9",
        "extracao": "sem_descricao",
        "modelo": "mistral-nemo",
        "pasta_saida": "ablacao_K50_qald9_sem_descricao_mistral_zero_shot_v2"
    },

    {
        "dataset": "qald9",
        "extracao": "com_descricao",
        "modelo": "mistral-nemo",
        "pasta_saida": "ablacao_K50_qald9_com_descricao_mistral_zero_shot_v2"
    },


    # LCQUAD2

    {
        "dataset": "lcquad2",
        "extracao": "sem_descricao",
        "modelo": "gemma3:12b",
        "pasta_saida": "ablacao_K50_lcquad2_sem_descricao_zero_shot_v2"
    },

    {
        "dataset": "lcquad2",
        "extracao": "com_descricao",
        "modelo": "gemma3:12b",
        "pasta_saida": "ablacao_K50_lcquad2_com_descricao_zero_shot_v2"
    },


    {
        "dataset": "lcquad2",
        "extracao": "sem_descricao",
        "modelo": "mistral-nemo",
        "pasta_saida": "ablacao_K50_lcquad2_sem_descricao_mistral_zero_shot_v2"
    },

    {
        "dataset": "lcquad2",
        "extracao": "com_descricao",
        "modelo": "mistral-nemo",
        "pasta_saida": "ablacao_K50_lcquad2_com_descricao_mistral_zero_shot_v2"
    },


    # Adicione mais configurações conforme necessário...
]

# ==========================================
# 3. MOTOR DO ORQUESTRADOR
# ==========================================
def rodar_orquestrador(configs, nprobe=256):
    for idx, config in enumerate(configs):
        dataset_name = config.get("dataset", "").lower()
        extracao = config.get("extracao", "").lower()
        modelo = config.get("modelo", "gemma3:12b")
        pasta_saida = config.get("pasta_saida")
        
        if not pasta_saida:
            print(f"❌ Erro na config {idx}: 'pasta_saida' não definida. Pulando...")
            continue
            
        if dataset_name not in MAPEAMENTO_DATASETS:
            print(f"❌ Erro na config {idx}: Dataset '{dataset_name}' inválido. Pulando...")
            continue
            
        if extracao not in ["com_descricao", "sem_descricao"]:
            print(f"❌ Erro na config {idx}: 'extracao' deve ser 'com_descricao' ou 'sem_descricao'. Pulando...")
            continue
            
        # Definindo qual script chamar
        script_alvo = "scripts/rodar_lotes_estrategias_com_descricao.py" if extracao == "com_descricao" else "scripts/rodar_lotes_estrategias_sem_descricao.py"
        dados_dataset = MAPEAMENTO_DATASETS[dataset_name]
        
        print(f"\n" + "="*70)
        print(f"🚀 INICIANDO EXECUÇÃO [{idx+1}/{len(configs)}]: {pasta_saida}")
        print(f"📊 Dataset: {dataset_name} | 🤖 Modelo: {modelo} | 📝 Tipo: {extracao}")
        print("="*70)

        # Montando o comando como uma lista
        comando = [
            "python", script_alvo,
            "--dataset_path", dados_dataset["path"],
            "--dataset_module", dados_dataset["module"],
            "--faiss_completo_path", dados_dataset["faiss_completo"],
            "--faiss_nomes_path", dados_dataset["faiss_nomes"],
            "--bm25_completo_path", dados_dataset["bm25_completo"],
            "--bm25_nomes_path", dados_dataset["bm25_nomes"],
            "--dict_path", dados_dataset["dict_path"],
            "--resultados_dir", pasta_saida,
            "--model", modelo,
            "--nprobe", str(nprobe)
        ]
        
        # Executando o subprocesso e travando até acabar
        try:
            subprocess.run(comando, check=True)
            print(f"✅ Execução de '{pasta_saida}' concluída com sucesso!\n")
        except subprocess.CalledProcessError as e:
            print(f"❌ Falha ao executar '{pasta_saida}'. Erro: {e}\n")
            # Em caso de erro, interrompe o loop para você investigar, 
            # mas você pode comentar a linha abaixo se preferir que ele continue para as próximas.
            break 

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Orquestrador de Ablações Controlado")
    parser.add_argument("--nprobe", type=int, default=256)
    args = parser.parse_args()

    rodar_orquestrador(CONFIGURACOES_PARA_RODAR, args.nprobe)