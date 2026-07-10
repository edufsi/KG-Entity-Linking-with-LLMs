import argparse
import importlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(
        description="Extrai dados da DBpedia e constrói Índices Duplos (Entidades vs. Relações) para FAISS e BM25."
    )
    parser.add_argument(
        "--extractor",
        required=True,
        help="Ex: src.kg_preparation.extractors.dbpedia_hdt ou src.kg_preparation.extractors.dbpedia_virtuoso",
    )
    parser.add_argument("--source", required=True, help="Arquivo HDT ou endpoint SPARQL.")
    parser.add_argument(
        "--output_prefix",
        required=True,
        help="Prefixo dos arquivos gerados. Ex: data/indexes/dbpedia_2016_04",
    )
    parser.add_argument("--batch_size", type=int, default=128)
    parser.add_argument("--tamanho_lote", type=int, default=100000)
    args = parser.parse_args()

    from src.kg_preparation.faiss_builder import construir_faiss_em_lotes
    from src.retrieval.bm25_utils import construir_e_salvar_bm25

    # Cria a pasta de destino caso não exista
    pasta_destino = os.path.dirname(args.output_prefix)
    if pasta_destino:
        os.makedirs(pasta_destino, exist_ok=True)

    extrator_module = importlib.import_module(args.extractor)

    # 1. ETAPA DE EXTRAÇÃO (Gera simultaneamente o _entities.json e o _relations.json)
    caminho_json_entidades = f"{args.output_prefix}_entities.json"
    caminho_json_relacoes = f"{args.output_prefix}_relations.json"

    if not os.path.exists(caminho_json_entidades) or not os.path.exists(caminho_json_relacoes):
        print(f"\n🚀 Iniciando extração de Índice Duplo com o módulo: {args.extractor}...")
        # O novo contrato do extrator recebe o prefixo para poder salvar os 2 arquivos no final
        extrator_module.construct_dataset(args.source, args.output_prefix)
    else:
        print(f"\n⏭️ Arquivos JSON já existem no disco! Pulando extração.")

    # 2. ETAPA DE CONSTRUÇÃO DE ÍNDICES (Loop para gerar FAISS e BM25 para Entidades e Relações)
    tipos_indice = ["entities", "relations"]

    for tipo in tipos_indice:
        print(f"\n=======================================================")
        print(f"⚙️ PROCESSANDO ÍNDICE DE: {tipo.upper()}")
        print(f"=======================================================")

        caminho_json = f"{args.output_prefix}_{tipo}.json"
        caminho_map = f"{args.output_prefix}_{tipo}_mapping.json"
        caminho_faiss = f"{args.output_prefix}_{tipo}_index.faiss"
        caminho_bm25 = f"{args.output_prefix}_{tipo}_index.bm25"

        if not os.path.exists(caminho_json):
            print(f"⚠️ Aviso: Arquivo {caminho_json} não foi encontrado. Pulando este índice.")
            continue

        # A. Constrói o Índice Vetorial (FAISS)
        if not os.path.exists(caminho_faiss):
            print(f"🧠 [FAISS - {tipo}] Construindo tensores semânticos em lotes...")
            construir_faiss_em_lotes(
                caminho_entrada=caminho_json,
                caminho_mapping=caminho_map,
                caminho_faiss=caminho_faiss,
                tamanho_lote=args.tamanho_lote,
                batch_size=args.batch_size,
            )
        else:
            print(f"⏭️ [FAISS - {tipo}] Arquivo já existe: {caminho_faiss}")

        # B. Constrói o Índice Léxico (BM25)
        if not os.path.exists(caminho_bm25):
            print(f"📚 [BM25 - {tipo}] Construindo árvore sintática...")
            with open(caminho_json, "r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            construir_e_salvar_bm25(dados, caminho_bm25)
        else:
            print(f"⏭️ [BM25 - {tipo}] Arquivo já existe: {caminho_bm25}")

    print("\n🎉 Pipeline de preparação concluído com sucesso! Índices duplos prontos.")


if __name__ == "__main__":
    main()