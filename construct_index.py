import numpy as np
import faiss
import json
import os

def resgatar_indice_faiss(caminho_npy, caminho_json_entrada, prefixo_saida):
    print("📂 Carregando a matriz de embeddings salva no HD...")
    # mmap_mode='r' permite ler o arquivo direto do disco sem estourar a RAM!
    vectors = np.load(caminho_npy, mmap_mode='r').astype('float32')
    dimensao = vectors.shape[1]
    total_itens = vectors.shape[0]
    print(f"📊 Encontrados {total_itens} vetores com dimensão {dimensao}.")

    print("📂 Carregando o arquivo JSON original para reconstruir o mapeamento...")
    with open(caminho_json_entrada, 'r', encoding='utf-8') as f:
        dados_originais = json.load(f)
    
    # Reconstrói a lista ordenada de URIs exatamente na mesma ordem do arquivo
    lista_uris = list(dados_originais.keys())
    
    
    if len(lista_uris) != total_itens:
        print(f"⚠️ Aviso: O JSON tem {len(lista_uris)} chaves, mas o NPY tem {total_itens} vetores!")
        # Ajusta para o menor caso o script tenha caído antes de processar as últimas linhas
        total_itens = min(len(lista_uris), total_itens)

    print("🧠 Inicializando o motor geométrico do FAISS...")
    # FlatL2 é o padrão do seu faiss_builder original
    index = faiss.IndexFlatL2(dimensao)
    
    # Alimentamos o FAISS em pedaços (lotes) de 50.000 para não dar OOM nem na máquina boa!
    lote_tamanho = 50000
    for i in range(0, total_itens, lote_tamanho):
        fim = min(i + lote_tamanho, total_itens)
        blocos_vetores = np.array(vectors[i:fim]) # Força carregamento temporário desse pedaço
        index.add(blocos_vetores)
        print(f"   ➕ Indexados {fim}/{total_itens} recursos...")

    # Cria o arquivo de mapeamento id_faiss -> URI
    print("🧹 Gerando arquivo de mapeamento ID -> URI...")
    mapping_dict = {str(i): lista_uris[i] for i in range(total_itens)}
    
    caminho_faiss = f"{prefixo_saida}_index.faiss"
    caminho_map = f"{prefixo_saida}_mapping.json"

    print(f"💾 Salvando índice FAISS finalizado em: {caminho_faiss}")
    faiss.write_index(index, caminho_faiss)
    
    print(f"💾 Salvando mapeamento ID em: {caminho_map}")
    with open(caminho_map, 'w', encoding='utf-8') as f:
        json.dump(mapping_dict, f, ensure_ascii=False, indent=2)

    print("🚀 [Resgate FAISS] Concluído com sucesso total! Dados salvos.")

# Ajuste os caminhos abaixo conforme a sua pasta
resgatar_indice_faiss(
    caminho_npy="tmp_vectors.npy", 
    caminho_json_entrada="dbpedia_2016_10_hdt_entities.json", 
    prefixo_saida="dbpedia_2016_10_hdt_entities"
)