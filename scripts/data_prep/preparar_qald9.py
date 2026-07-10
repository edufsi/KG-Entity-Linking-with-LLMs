import json
import re

def carregar_dataset_qald(caminho_json):
    print(f"📂 Carregando QALD-9 de: {caminho_json}")
    with open(caminho_json, 'r', encoding='utf-8') as f:
        dados = json.load(f)
    
    perguntas_processadas = []
    
    # Regex para capturar URIs da DBpedia dentro do SPARQL
    # Captura tanto <http://dbpedia.org/resource/Entidade> quanto dbr:Entidade ou res:Entidade
    padrao_uri_dbpedia = r'<(http://dbpedia\.org/resource/[^>]+)>|(?:dbr|res):([a-zA-Z0-9_\-\(\)\.\,\'\+]+)'

    for item in dados.get("questions", []):
        id_pergunta = item.get("id", "Desconhecido")
        
        # 1. Pega a pergunta em Inglês
        pergunta_texto = ""
        for lang_dict in item.get("question", []):
            if lang_dict.get("language") == "en":
                pergunta_texto = lang_dict.get("string", "")
                break
                
        # 2. Pega a query SPARQL original (Ground Truth)
        sparql_query = item.get("query", {}).get("sparql", "")
        
        # 3. Extrai as Entidades Ouro (Gold Standard) da Query
        entidades_ouro = []
        matches = re.findall(padrao_uri_dbpedia, sparql_query)
        
        for match in matches:
            # O Regex retorna uma tupla dependendo de qual lado do 'OU' (|) deu match
            uri_extraida = match[0] if match[0] else match[1]
            
            # Limpa o prefixo longo se houver, mantendo o padrão 'dbr:Entidade'
            nome_entidade = uri_extraida.replace("http://dbpedia.org/resource/", "")
            uri_formatada = f"dbr:{nome_entidade}"
            
            if uri_formatada not in entidades_ouro:
                entidades_ouro.append(uri_formatada)
                
        # Só adiciona se tiver pelo menos uma entidade (algumas queries do QALD são apenas matemáticas)
        if pergunta_texto and entidades_ouro:
            perguntas_processadas.append({
                "id": id_pergunta,
                "pergunta": pergunta_texto,
                "gold_entities": entidades_ouro
            })

    print(f"✅ Extração concluída! {len(perguntas_processadas)} perguntas com entidades encontradas.")
    return perguntas_processadas

# ==========================================
# TESTE
# ==========================================
if __name__ == "__main__":
    # Supondo que você baixou o qald-9-test.json
    dados_qald = carregar_dataset_qald("qald-9-test.json")
    