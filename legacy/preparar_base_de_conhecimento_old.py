import argparse
import importlib
import json
import os

# Importa a sua função otimizada para memória que já constrói o FAISS
# Certifique-se de que o arquivo dataset_to_map_and_faiss.py esteja na mesma pasta
from dataset_to_map_and_faiss import construir_faiss_em_lotes
from src.retrieval.bm25_utils import construir_e_salvar_bm25

def main():
    parser = argparse.ArgumentParser(description="Pipeline Completo: Extração do KG -> JSON -> Índice FAISS")
    parser.add_argument("--extractor", required=True, 
                        help="Ex: kg_extractors.hdt_extractor ou kg_extractors.virtuoso_extractor")
    parser.add_argument("--source", required=True, 
                        help="Caminho do arquivo HDT, URL do Virtuoso ou Endpoint do Wikidata")
    parser.add_argument("--output_prefix", required=True, 
                        help="Prefixo para os arquivos de saída (Ex: data/indexes/dbpedia_2016_04)")
    
    args = parser.parse_args()
    
    # 1. Definir automaticamente os nomes dos arquivos
    caminho_json = f"{args.output_prefix}_entities.json"
    caminho_map = f"{args.output_prefix}_mapping.json"
    caminho_faiss = f"{args.output_prefix}_index.faiss"
    caminho_bm25 = f"{args.output_prefix}_index.bm25"


    # Garante que a pasta de destino exista
    pasta_destino = os.path.dirname(caminho_json)
    if pasta_destino:
        os.makedirs(pasta_destino, exist_ok=True)
    
    print("=========================================================")
    print("🚀 INICIANDO PREPARAÇÃO DA BASE DE CONHECIMENTO 🚀")
    print("=========================================================\n")
    
    # ==========================================
    # ETAPA 1: EXTRAÇÃO DO CONHECIMENTO
    # ==========================================
    print(f"🔌 ETAPA 1: Carregando extrator '{args.extractor}'...")
    extrator_module = importlib.import_module(args.extractor)
    
    # Executa a extração apenas se o JSON ainda não existir (evita refazer horas de trabalho)
    if not os.path.exists(caminho_json):
        print(f"📥 Iniciando extração a partir de: {args.source}")
        extrator_module.construct_dataset(args.source, caminho_json)
        print(f"✅ Arquivo JSON gerado em: {caminho_json}")
    else:
        print(f"⏭️ O arquivo {caminho_json} já existe! Pulando etapa de extração.")

    print("\n---------------------------------------------------------")
    
    # ==========================================
    # ETAPA 2: CRIAÇÃO DO ÍNDICE FAISS
    # ==========================================
    print("🧠 ETAPA 2: Construindo mapeamento e índice vetorial FAISS...")
    
    if not os.path.exists(caminho_faiss):
        # Usa a sua função que usa memmap e salva em lotes para não estourar a RAM
        construir_faiss_em_lotes(
            caminho_entrada=caminho_json, 
            caminho_mapping=caminho_map, 
            caminho_faiss=caminho_faiss,
            tamanho_lote=100000, 
            batch_size=128
        )
        print(f"✅ Mapping gerado em: {caminho_map}")
        print(f"✅ Índice FAISS gerado em: {caminho_faiss}")
    else:
        print(f"⏭️ O arquivo {caminho_faiss} já existe! Pulando construção do índice.")


    print("\n---------------------------------------------------------")
    print("⚡ ETAPA 3: Construindo Índice Lexical (BM25)...")

    if not os.path.exists(caminho_bm25):
        # Lemos o JSON de entidades gerado na Etapa 1
        with open(caminho_json, 'r', encoding='utf-8') as f:
            dados_entidades = json.load(f)
            
        # Constrói e salva
        construir_e_salvar_bm25(dados_entidades, caminho_bm25)
    else:
        print(f"⏭️ O arquivo {caminho_bm25} já existe! Pulando.")


    print("\n=========================================================")
    print("🎉 PIPELINE DE PREPARAÇÃO CONCLUÍDO COM SUCESSO! 🎉")
    print("=========================================================")

if __name__ == "__main__":
    main()