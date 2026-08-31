import json
import os

def converter_json_para_jsonl(caminho_entrada, caminho_saida, tipo_prefixo):
    print(f"⏳ Lendo {caminho_entrada}...")
    
    # 1. Carrega o seu mapeamento original
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        dict_mapeamento = json.load(f)
    
    print(f"📦 {len(dict_mapeamento)} itens encontrados. Convertendo para JSONL...")
    
    # 2. Cria o arquivo JSONL de saída
    with open(caminho_saida, 'w', encoding='utf-8') as f:
        for uri, descricao in dict_mapeamento.items():
            
            # Limpa a URI para gerar um "nome legível" que ajuda muito na busca léxica
            # Ex: "dbr:Pontiac_G8" vira "Pontiac G8"
            # Ex: "dbo:director" vira "director"
            nome_limpo = uri.replace(tipo_prefixo, "").replace("_", " ")
            
            # Se a descrição estiver vazia ou for nula, deixa só o nome
            texto_descricao = descricao if descricao else ""
            
            # O Pyserini EXIGE estritamente as chaves "id" e "contents"
            doc = {
                "id": uri,
                "contents": f"{nome_limpo} {texto_descricao}".strip()
            }
            
            # Escreve a linha no formato JSON (sem indentação)
            f.write(json.dumps(doc, ensure_ascii=False) + '\n')
            
    print(f"✅ Arquivo gerado com sucesso: {caminho_saida}\n")


if __name__ == "__main__":
    # --- CONFIGURAÇÕES PARA 2016-04 ---
    pasta_base = "data/indexes/2016-04"
    
    # 1. Converter Entidades
    converter_json_para_jsonl(
        caminho_entrada = os.path.join(pasta_base, "dbpedia_2016_04_virtuoso_entities.json"),
        caminho_saida   = os.path.join(pasta_base, "pyserini_entities.jsonl"),
        tipo_prefixo    = "dbr:" # Prefixo que será limpo do nome
    )
    
    # 2. Converter Relações (Ajuste o nome do arquivo de entrada conforme o seu projeto)
    converter_json_para_jsonl(
        caminho_entrada = os.path.join(pasta_base, "dbpedia_2016_04_virtuoso_relations.json"),
        caminho_saida   = os.path.join(pasta_base, "pyserini_relations.jsonl"),
        tipo_prefixo    = "dbo:" # Geralmente relações usam dbo: ou dbp:
    )