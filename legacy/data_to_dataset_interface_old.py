import argparse
import importlib

def main():
    parser = argparse.ArgumentParser(description="Extrai entidades e classes de um KG para um JSON padronizado")
    parser.add_argument("--extractor", required=True, help="Ex: extractors.hdt_extractor ou extractors.virtuoso_extractor")
    parser.add_argument("--source", required=True, help="Caminho do arquivo HDT, URL do Virtuoso ou Endpoint do Wikidata")
    parser.add_argument("--output", required=True, help="Caminho para salvar o JSON final (Ex: base_dbpedia_2016.json)")
    
    args = parser.parse_args()
    
    print(f"🔌 Carregando extrator: {args.extractor}")
    extrator_module = importlib.import_module(args.extractor)
    
    print(f"🚀 Iniciando extração a partir de: {args.source}")
    # A mágica acontece aqui. O orquestrador não sabe COMO é feito, só confia no módulo.
    extrator_module.construct_dataset(args.source, args.output)
    
    print(f"✅ Arquivo gerado em {args.output} com sucesso. Pronto para o FAISS!")

if __name__ == "__main__":
    main()