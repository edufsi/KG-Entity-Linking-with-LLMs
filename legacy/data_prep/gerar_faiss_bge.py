import json
import numpy as np
import faiss
from sentence_transformers import SentenceTransformer
import time

def construir_indice_faiss_em_lotes(caminho_json, caminho_index_saida, caminho_mapping_saida, batch_size=256, chunk_size=100000):
    print(f"📂 Carregando dados do JSON: {caminho_json}")
    with open(caminho_json, 'r', encoding='utf-8') as f:
        dados = json.load(f)
    
    uris = list(dados.keys())
    textos = list(dados.values())
    total_entidades = len(uris)
    print(f"✅ {total_entidades} entidades carregadas.")

    # Limpando o dicionário original da RAM, pois já temos as listas
    del dados 

    print("\n🧠 Carregando o modelo BAAI/bge-base-en-v1.5...")
    modelo = SentenceTransformer('BAAI/bge-base-en-v1.5', device='cuda')
    dimensao = modelo.get_sentence_embedding_dimension()
    
    # Criando o índice FAISS vazio
    index_faiss = faiss.IndexFlatIP(dimensao)

    print(f"\n🚀 Iniciando a geração em chunks de {chunk_size} entidades...")
    inicio_tempo = time.time()

    # Processamento em Chunks (Para não estourar a RAM do PC)
    for i in range(0, total_entidades, chunk_size):
        fim = min(i + chunk_size, total_entidades)
        print(f"\n🔄 Processando bloco {i} até {fim} ({(fim/total_entidades)*100:.1f}%)")
        
        chunk_textos = textos[i:fim]
        
        # Gera embeddings apenas para este bloco
        embeddings_chunk = modelo.encode(
            chunk_textos, 
            batch_size=batch_size, 
            show_progress_bar=True, 
            normalize_embeddings=True
        )
        
        # Adiciona ao FAISS
        index_faiss.add(embeddings_chunk)
        
        # Deleta a matriz da memória para evitar vazamento de RAM
        del embeddings_chunk

    tempo_total = time.time() - inicio_tempo
    print(f"\n⏱️ Tempo total de processamento: {tempo_total / 60:.2f} minutos.")

    print(f"💾 Salvando o índice FAISS em: {caminho_index_saida}")
    faiss.write_index(index_faiss, caminho_index_saida)

    print(f"💾 Salvando o mapeamento de URIs em: {caminho_mapping_saida}")
    with open(caminho_mapping_saida, 'w', encoding='utf-8') as f:
        json.dump(uris, f, ensure_ascii=False)
        
    print("🎉 Índice construído com sucesso!")

# ==========================================
if __name__ == "__main__":
    ARQUIVO_JSON = "entidades_para_biencoder.json"
    ARQUIVO_FAISS = "dbpedia_bge_index.faiss"
    ARQUIVO_MAPPING = "dbpedia_bge_mapping.json"
    
    construir_indice_faiss_em_lotes(
        ARQUIVO_JSON, 
        ARQUIVO_FAISS, 
        ARQUIVO_MAPPING, 
        batch_size=256, 
        chunk_size=100000  # A cada 100 mil ele salva no FAISS e limpa a RAM
    )