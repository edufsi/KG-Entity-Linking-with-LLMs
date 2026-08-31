from src.kg_preparation.faiss_builder import construir_faiss_em_lotes
from src.kg_preparation.faiss_builder_wikidata import construir_faiss_ivf_disco


ENTRADA_ENTIDADES_LCQUAD1 = "/mnt/d/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities.json"
MAPPING_ENTIDADES_LCQUAD1 = "/mnt/d/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_mapping.json"
SAIDA_FAISS_ENTIDADES_LCQUAD1 = "/mnt/d/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_faiss.faiss"

ENTRADA_ENTIDADES_QALD9 = "/mnt/d/data/indexes/2016-10/dbpedia_2016_10_hdt_entities.json"
MAPPING_ENTIDADES_QALD9 = "/mnt/d/data/indexes/2016-10/dbpedia_2016_10_hdt_entities_mapping.json"
SAIDA_FAISS_ENTIDADES_QALD9 = "/mnt/d/data/indexes/2016-10/dbpedia_2016_10_hdt_entities_faiss.faiss"

ENTRADA_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata-dump-formatado-2018-12-17.json"
MAPPING_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata-2018-12-17-mapping.json"
SAIDA_FAISS_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata_2018_12_entities_faiss.faiss"
SAIDA_DADOS_DISCO_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata_2018_12_entities.ivfdata"

"""construir_faiss_em_lotes(
    caminho_entrada=ENTRADA_ENTIDADES_LCQUAD1,
    caminho_mapping=MAPPING_ENTIDADES_LCQUAD1,
    caminho_faiss=SAIDA_FAISS_ENTIDADES_LCQUAD1,
    tamanho_lote=100_000)
"""


construir_faiss_em_lotes(
    caminho_entrada=ENTRADA_ENTIDADES_QALD9,
    caminho_mapping=MAPPING_ENTIDADES_QALD9,
    caminho_faiss=SAIDA_FAISS_ENTIDADES_QALD9,
    tamanho_lote=100_000)


"""
construir_faiss_ivf_disco(
    caminho_entrada=ENTRADA_ENTIDADES_LCQUAD2,
    caminho_mapping=MAPPING_ENTIDADES_LCQUAD2,
    caminho_faiss=SAIDA_FAISS_ENTIDADES_LCQUAD2,
    arquivo_dados_disco=SAIDA_DADOS_DISCO_ENTIDADES_LCQUAD2)
"""