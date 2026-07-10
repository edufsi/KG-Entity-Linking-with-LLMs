import json
import re
import signal
from tqdm import tqdm
from rdflib import Graph
from rdflib_hdt import HDTDocument



ARQUIVO_ENTRADA = "train-data.json"
ARQUIVO_SAIDA = "lcquad_train_purgado_local.json"
CAMINHO_HDT = "dbpedia2016-10/dbpedia2016-10.hdt" 

document = HDTDocument(CAMINHO_HDT)

PREFIXOS_SEGURANCA = """
PREFIX dbo: <http://dbpedia.org/ontology/>
PREFIX dbp: <http://dbpedia.org/property/>
PREFIX dbr: <http://dbpedia.org/resource/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""



if __name__ == "__main__":
    print("nb triples: %i" % document.total_triples)
    print("nb subjects: %i" % document.nb_subjects)
    print("nb predicates: %i" % document.nb_predicates)


    while True:
        try:
            input("Pressione Enter para sair...")
            break
        except KeyboardInterrupt:
            print("\nSaindo...")