import argparse
import importlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(
        description="Extrai entidades/classes da DBpedia e cria índices FAISS e BM25."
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

    caminho_json = f"{args.output_prefix}_entities.json"
    caminho_map = f"{args.output_prefix}_mapping.json"
    caminho_faiss = f"{args.output_prefix}_index.faiss"
    caminho_bm25 = f"{args.output_prefix}_index.bm25"

    pasta_destino = os.path.dirname(caminho_json)
    if pasta_destino:
        os.makedirs(pasta_destino, exist_ok=True)

    extrator_module = importlib.import_module(args.extractor)

    if not os.path.exists(caminho_json):
        extrator_module.construct_dataset(args.source, caminho_json)
    else:
        print(f"Arquivo já existe, pulando extração: {caminho_json}")

    if not os.path.exists(caminho_faiss):
        construir_faiss_em_lotes(
            caminho_entrada=caminho_json,
            caminho_mapping=caminho_map,
            caminho_faiss=caminho_faiss,
            tamanho_lote=args.tamanho_lote,
            batch_size=args.batch_size,
        )
    else:
        print(f"Arquivo já existe, pulando FAISS: {caminho_faiss}")

    if not os.path.exists(caminho_bm25):
        with open(caminho_json, "r", encoding="utf-8") as arquivo:
            dados_entidades = json.load(arquivo)
        construir_e_salvar_bm25(dados_entidades, caminho_bm25)
    else:
        print(f"Arquivo já existe, pulando BM25: {caminho_bm25}")


if __name__ == "__main__":
    main()
