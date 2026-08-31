import json
import re

def converter_lcquad2_para_formato_customizado(caminho_entrada, caminho_saida):
    print(f"Lendo {caminho_entrada}...")
    
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        dados_originais = json.load(f)

    dados_convertidos = []

    # RegEx para capturar Entidades (Ex: wd:Q188920)
    regex_entidades = re.compile(r'\bwd:(Q\d+)\b')
    
    # RegEx para capturar Propriedades (Ex: wdt:P2813, p:P26, ps:P22)
    regex_propriedades = re.compile(r'\b(?:wdt|p|ps|pq):(P\d+)\b')

    for item in dados_originais:
        sparql_query = item.get("sparql_wikidata", "")
        
        # Extrai os IDs e remove duplicatas usando set()
        ids_entidades = list(set(regex_entidades.findall(sparql_query)))
        ids_propriedades = list(set(regex_propriedades.findall(sparql_query)))
        
        # Reconstrói as URIs completas no padrão da Wikidata
        uris_entidades = [f"http://www.wikidata.org/entity/{q}" for q in ids_entidades]
        uris_propriedades = [f"http://www.wikidata.org/prop/direct/{p}" for p in ids_propriedades]

        # Monta o novo dicionário no formato esperado
        novo_item = {
            "id": str(item.get("uid", "")),
            "question": item.get("question", item.get("paraphrased_question", "")),
            "target_entities": uris_entidades,
            "target_properties": uris_propriedades
        }
        
        dados_convertidos.append(novo_item)

    # Salva o arquivo de saída formatado com indentação
    with open(caminho_saida, 'w', encoding='utf-8') as f:
        json.dump(dados_convertidos, f, indent=4, ensure_ascii=False)
        
    print(f"Sucesso! {len(dados_convertidos)} perguntas convertidas e salvas em {caminho_saida}.")

# Exemplo de uso:
converter_lcquad2_para_formato_customizado('test_lcquad2.json', 'lcquad2-uris-test-data.json')