import json
import time
import os
import re

def extrair_dbp_das_definicoes(caminho_arquivo):
    if not os.path.exists(caminho_arquivo):
        print(f"❌ Ficheiro não encontrado: {caminho_arquivo}")
        return

    print(f"🚀 A ler o dicionário de propriedades: {caminho_arquivo}")
    inicio = time.time()
    
    dict_dbp = {}
    linhas_lidas = 0
    
    with open(caminho_arquivo, 'r', encoding='utf-8', errors='ignore') as f:
        for linha in f:
            linhas_lidas += 1
            
            # Estamos à procura de linhas que definem as propriedades brutas
            if not linha.startswith('<http://dbpedia.org/property/'):
                continue
                
            partes = linha.split(' ', 2)
            if len(partes) < 3: 
                continue
                
            sujeito = partes[0].strip('<>')
            predicado = partes[1].strip('<>')
            objeto = partes[2]
            
            uri_curta = sujeito.replace("http://dbpedia.org/property/", "dbp:")
            
            if uri_curta not in dict_dbp:
                # Inicializa a propriedade com um nome baseado na URI caso não tenha label
                nome_fallback = sujeito.split('/')[-1].replace('_', ' ')
                dict_dbp[uri_curta] = {
                    "name": nome_fallback,
                    "description": "" # Vamos preencher abaixo
                }
            
            # Se a linha for o Rótulo (Label) oficial em inglês
            if predicado == 'http://www.w3.org/2000/01/rdf-schema#label' and '@en' in objeto:
                match = re.search(r'"([^"]*)"', objeto)
                if match:
                    dict_dbp[uri_curta]["name"] = match.group(1)

    print(f"✅ Ficheiro lido! Encontradas {len(dict_dbp)} propriedades únicas.")
    
    # Passo de Blindagem para o FAISS
    for uri, dados in dict_dbp.items():
        nome = dados["name"]
        # Criamos a descrição sintética forte para indexação
        dados["description"] = f"DBpedia infobox property mapping to {nome}."

    caminho_saida = "novas_relacoes_dbp.json"
    print(f"💾 A guardar as relações em {caminho_saida}...")
    with open(caminho_saida, 'w', encoding='utf-8') as f:
        json.dump(dict_dbp, f, ensure_ascii=False, indent=2)
        
    tempo = round(time.time() - inicio, 2)
    print(f"🚀 Extração concluída com sucesso em {tempo} segundos!")

if __name__ == "__main__":
    # ⚠️ Aponte para o ficheiro de DEFINIÇÕES (descomprimido .ttl ou .nt)
    caminho_definicoes = "/mnt/d/lcquad_2016_4_en/dbpedia_2016_04_core_en/infobox_property_definitions_en.ttl" 
    extrair_dbp_das_definicoes(caminho_definicoes)