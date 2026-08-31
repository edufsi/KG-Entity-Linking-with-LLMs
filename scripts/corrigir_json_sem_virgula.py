import os




ENTRADA_ENTIDADES_LCQUAD1 = "/mnt/d/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities.json"

ENTRADA_ENTIDADES_QALD9 = "/mnt/d/data/indexes/2016-10/dbpedia_2016_10_hdt_entities.json"

ENTRADA_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata-dump-formatado-2018-12-17.json"






def corrigir_json_no_mesmo_arquivo(caminho_arquivo):
    print(f"🔧 Corrigindo formatação de JSON inválido diretamente em: {caminho_arquivo}")
    
    caminho_temp = caminho_arquivo + ".tmp"
    
    with open(caminho_arquivo, 'r', encoding='utf-8') as f_in, open(caminho_temp, 'w', encoding='utf-8') as f_out:
        aguardando_proximo_item = False
        
        for linha in f_in:
            linha_strip = linha.strip()
            
            # Se a linha for totalmente vazia, apenas escrevemos e mantemos o estado
            if not linha_strip:
                f_out.write(linha)
                continue
                
            # Se a gente estava esperando o próximo item e achou uma linha que começa com aspas (início de URI)
            if aguardando_proximo_item and linha_strip.startswith('"'):
                # Inserimos a vírgula que faltava na linha atual
                f_out.write(linha.replace(linha_strip, f",{linha_strip}", 1))
                aguardando_proximo_item = False
            else:
                f_out.write(linha)
                
            # Se esta linha fecha um objeto (termina com '}'), ligamos o alerta para o próximo item
            if linha_strip == '}':
                aguardando_proximo_item = True
            else:
                # Se encontrou outra coisa no meio (como linhas em branco que já tratamos), 
                # mantemos o alerta ligado, senão desligamos
                if linha_strip:
                    aguardando_proximo_item = False

    # Substitui o arquivo original pelo temporário corrigido
    os.replace(caminho_temp, caminho_arquivo)
    print(f"✅ Arquivo corrigido e sobrescrito com sucesso: {caminho_arquivo}")

# Exemplo de uso:
corrigir_json_no_mesmo_arquivo(ENTRADA_ENTIDADES_QALD9)



