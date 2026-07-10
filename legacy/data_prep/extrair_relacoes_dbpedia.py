import re
import json
from hdt import HDTDocument

def quebrar_camel_case(uri):
    """Transforma 'http://.../birthPlace' em 'birth place'"""
    # Pega apenas a última parte da URI
    nome_bruto = uri.split('/')[-1].replace('>', '')
    
    # Adiciona espaço antes de letras maiúsculas (CamelCase)
    texto_espacado = re.sub('([a-z0-9])([A-Z])', r'\1 \2', nome_bruto)
    
    # Remove underlines e deixa tudo minúsculo
    texto_limpo = texto_espacado.replace('_', ' ').lower().strip()
    return texto_limpo

def extrair_relacoes_hdt(caminho_hdt, caminho_saida_json):
    print("📂 Carregando índice HDT...")
    documento = HDTDocument(caminho_hdt)
    
    relacoes_dict = {}
    
    # Na DBpedia, as relações são tipadas com um desses três tipos oficiais do RDF/OWL
    tipos_relacao = [
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#Property",
        "http://www.w3.org/2002/07/owl#ObjectProperty",
        "http://www.w3.org/2002/07/owl#DatatypeProperty"
    ]
    
    predicado_tipo = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    
    print("🔍 Vasculhando o grafo por Relações (Propriedades)...")
    for tipo in tipos_relacao:
        triplas, _ = documento.search_triples("", predicado_tipo, tipo)
        for s, p, o in triplas:
            # Filtra apenas o que for do namespace oficial da DBpedia (dbo ou dbp)
            if s.startswith("http://dbpedia.org/ontology/") or s.startswith("http://dbpedia.org/property/"):
                # Cria a URI curta (ex: dbo:spouse)
                uri_curta = s.replace("http://dbpedia.org/ontology/", "dbo:").replace("http://dbpedia.org/property/", "dbp:")
                
                # Aplica a mágica da NLP para gerar o texto de busca
                texto_busca = quebrar_camel_case(s)
                
                relacoes_dict[uri_curta] = texto_busca

    print(f"✅ Sucesso! {len(relacoes_dict)} relações únicas extraídas e limpas.")
    
    with open(caminho_saida_json, 'w', encoding='utf-8') as f:
        json.dump(relacoes_dict, f, indent=4)

# Execute:
extrair_relacoes_hdt("dbpedia2016-10/dbpedia2016-10.hdt", "lista_uris_relacoes.json")