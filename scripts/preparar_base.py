import argparse
import importlib
import json
import os
import sys
from pathlib import Path
import ijson

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(
        description="Extrai dados da DBpedia e constrói Índices Duplos (Entidades vs. Relações) para FAISS e BM25 em versões Completas e Apenas Nomes."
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

    # Importando as duas funções do FAISS e a do BM25
    from src.kg_preparation.faiss_builder_wikidata import construir_faiss_em_lotes, construir_faiss_apenas_nomes_em_lotes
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
        extrator_module.construct_dataset(args.source, args.output_prefix)
    else:
        print(f"\n⏭️ Arquivos JSON já existem no disco! Pulando extração.")




    # 2. ETAPA DE CONSTRUÇÃO DE ÍNDICES
    tipos_indice = ["entities", "relations"]

    for tipo in tipos_indice:
        print(f"\n=======================================================")
        print(f"⚙️ PROCESSANDO ÍNDICE DE: {tipo.upper()}")
        print(f"=======================================================")

        caminho_json = f"{args.output_prefix}_{tipo}.json"
        caminho_map = f"{args.output_prefix}_{tipo}_mapping.json"
        
        # Mantendo o nome antigo para o completo não quebrar códigos antigos


        caminho_faiss_completo = f"{args.output_prefix}_{tipo}_faiss.faiss" 
        caminho_faiss_nomes = f"{args.output_prefix}_{tipo}_nomes_faiss.faiss"

        print(caminho_faiss_nomes)
        
        caminho_bm25_completo = f"{args.output_prefix}_{tipo}_index.bm25"
        caminho_bm25_nomes = f"{args.output_prefix}_{tipo}_index_nomes.bm25"

        if not os.path.exists(caminho_json):
            print(f"⚠️ Aviso: Arquivo {caminho_json} não foi encontrado. Pulando este índice.")
            continue

        # ==============================================================
        # A. CONSTRUÇÃO DOS ÍNDICES VETORIAIS (FAISS)
        # ==============================================================
        
        arquivo_checkpoint = caminho_faiss_completo + ".checkpoint"

        # A1. FAISS Completo (Nome + Descrição)
        if not os.path.exists(caminho_faiss_completo) or os.path.exists(arquivo_checkpoint):
            print(f"🧠 [FAISS COMPLETO - {tipo}] Construindo tensores semânticos (Nome + Descrição)...")
            construir_faiss_em_lotes(
                caminho_entrada=caminho_json,
                caminho_mapping=caminho_map,
                caminho_faiss=caminho_faiss_completo,
                tamanho_lote=args.tamanho_lote,
                batch_size=args.batch_size,
            )
        else:
            print(f"⏭️ [FAISS COMPLETO - {tipo}] Arquivo já existe: {caminho_faiss_completo}")



        arquivo_checkpoint = caminho_faiss_nomes + ".checkpoint"

        # A2. FAISS Apenas Nomes
        if not os.path.exists(caminho_faiss_nomes) or os.path.exists(arquivo_checkpoint):
            print(f"🧠 [FAISS NOMES - {tipo}] Construindo tensores semânticos (Apenas Nomes)...")
            construir_faiss_apenas_nomes_em_lotes(
                caminho_entrada=caminho_json,
                caminho_mapping=caminho_map, # Reutiliza o mesmo arquivo de mapeamento, os IDs não mudam
                caminho_faiss=caminho_faiss_nomes,
                tamanho_lote=args.tamanho_lote,
                batch_size=args.batch_size,
            )
        else:
            print(f"⏭️ [FAISS NOMES - {tipo}] Arquivo já existe: {caminho_faiss_nomes}")


        # ==============================================================
        # B. CONSTRUÇÃO DOS ÍNDICES LÉXICOS (BM25)
        # ==============================================================
        def gerador_bm25(caminho):
            with open(caminho, 'r', encoding='utf-8') as f:
                for uri, dados in ijson.kvitems(f, ''):
                    yield uri, dados

        # B1. BM25 Completo (Nome + Descrição)
        if not os.path.exists(caminho_bm25_completo):
            print(f"📚 [BM25 COMPLETO - {tipo}] Construindo árvore sintática (Nome + Descrição)...")
            gerador_completo = gerador_bm25(caminho_json)
            construir_e_salvar_bm25(gerador_completo, caminho_bm25_completo, apenas_nome=False)
        else:
            print(f"⏭️ [BM25 COMPLETO - {tipo}] Arquivo já existe: {caminho_bm25_completo}")

        # B2. BM25 Apenas Nomes
        if not os.path.exists(caminho_bm25_nomes):
            print(f"📚 [BM25 NOMES - {tipo}] Construindo árvore sintática (Apenas Nomes)...")
            gerador_nomes = gerador_bm25(caminho_json)
            construir_e_salvar_bm25(gerador_nomes, caminho_bm25_nomes, apenas_nome=True)
        else:
            print(f"⏭️ [BM25 NOMES - {tipo}] Arquivo já existe: {caminho_bm25_nomes}")

    print("\n🎉 Pipeline de preparação concluído com sucesso! Os 4 índices (FAISS x2, BM25 x2) estão prontos.")


if __name__ == "__main__":
    main()