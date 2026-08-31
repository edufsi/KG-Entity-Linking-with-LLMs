import gzip
import json
import re

def converter_wikidata_para_formato_dbpedia(caminho_entrada, caminho_saida):
    print(f"Iniciando extração para o formato de dicionário de {caminho_entrada}...")
    contador = 0
    
    # Abre o gz para leitura e um novo arquivo para escrita
    with gzip.open(caminho_entrada, "rt", encoding="utf-8") as f_in, \
         open(caminho_saida, "w", encoding="utf-8") as f_out:
        
        # Abre a chave do grande objeto JSON global
        f_out.write("{\n")
        primeiro_item = True
        
        for linha in f_in:
            linha = linha.strip()
            
            # Pula o início e fim do array JSON do dump original
            if not linha or linha == "[" or linha == "]":
                continue
            if linha.endswith(","):
                linha = linha[:-1]
                
            try:
                entidade = json.loads(linha)
                
                # Garante que estamos lidando apenas com itens (entidades)
                if entidade.get("type") != "item":
                    continue
                    
                id_entidade = entidade.get("id")
                
                # Pega apenas o label em inglês
                labels = entidade.get("labels", {})
                nome = labels.get("en", {}).get("value")
                
                # Se a entidade não tiver nome em inglês, não será útil para o seu pipeline.
                # Ignorá-las vai poupar ainda mais espaço.
                if not nome:
                    continue
                
                # Processa a descrição em inglês
                descriptions = entidade.get("descriptions", {})
                desc_completa = descriptions.get("en", {}).get("value", "")
                
                if desc_completa:
                    # Divide em sentenças pelas pontuações finais
                    sentencas = re.split(r"(?<=[.!?])\s+", desc_completa)
                    if len(sentencas) > 2:
                        desc_final = " ".join(sentencas[:2])
                    else:
                        desc_final = desc_completa
                else:
                    desc_final = ""
                
                # Monta a estrutura igual à sua: {"name": "...", "description": "..."}
                dados_entidade = {
                    "name": nome,
                    "description": desc_final
                }
                
                # Adiciona a vírgula antes de cada novo item (exceto o primeiro)
                if not primeiro_item:
                    f_out.write(",\n")
                else:
                    primeiro_item = False
                    
                # Escreve diretamente a string formatada no arquivo
                # Ex: "Q31": {"name": "Belgium", "description": "federal constitutional monarchy..."}
                linha_json = f'  "{id_entidade}": {json.dumps(dados_entidade, ensure_ascii=False)}'
                f_out.write(linha_json)
                
                contador += 1
                
                # Mostra o progresso no terminal
                if contador % 100000 == 0:
                    print(f"Processadas {contador} entidades em inglês...")
                    print(f"Última entidade processada: {id_entidade} - {nome}")
                    
            except json.JSONDecodeError:
                continue
        
        # Fecha a chave do grande objeto JSON global
        f_out.write("\n}")
        
    print(f"Finalizado com sucesso! {contador} entidades salvas em {caminho_saida}")

# Execução:
converter_wikidata_para_formato_dbpedia("/mnt/d/wikidata-dump-2018-12-17.json.gz", "/mnt/d/wikidata-dump-formatado-2018-12-17.json")