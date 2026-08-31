import json
import numpy as np
import faiss
import time
import gc
import torch
import os
from sentence_transformers import SentenceTransformer
from config import BGE_MODEL_NAME

def construir_faiss_em_lotes(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote=100000, batch_size=128):
    print(f"📂 1. Lendo os dados brutos de: {caminho_entrada}")
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        dados = json.load(f)
        
    uris = list(dados.keys())
    textos = [f"{v.get('name', '')}: {v.get('description', '')}" for v in dados.values()]
    total = len(uris)
    
    # 2. Salvar o mapping imediatamente (linha única)
    print(f"💾 2. Salvando mapeamento em: {caminho_mapping}")
    with open(caminho_mapping, 'w', encoding='utf-8') as f:
        json.dump(uris, f, ensure_ascii=False, separators=(',', ':'))

    # Libera o dicionário original da RAM!
    del dados 
    gc.collect()

    print("\n🧠 3. Carregando o modelo...")
    modelo = SentenceTransformer(BGE_MODEL_NAME)
    dimensao = modelo.get_sentence_embedding_dimension()
    
    # Prepara um arquivo NumPy temporário no disco (Memory-Mapped)
    # Isso permite salvar gigabytes de vetores direto no disco sem estourar a RAM
    arquivo_temp = f"{caminho_faiss}.tmp_vectors.npy"
    vetores_disco = np.lib.format.open_memmap(arquivo_temp, mode='w+', dtype=np.float32, shape=(total, dimensao))

    print(f"\n🚀 4. Gerando embeddings em lotes seguros (Lotes de {tamanho_lote})...")
    inicio_tempo = time.time()
    
    

    # Processa de 100k em 100k
    for i in range(0, total, tamanho_lote):
        fim = min(i + tamanho_lote, total)
        print(f"   ⏳ Processando lote {i} até {fim}...")
        
        textos_lote = textos[i:fim]
        embeddings_lote = modelo.encode(
            textos_lote, batch_size=batch_size, show_progress_bar=True, normalize_embeddings=True
        )
        
        # Salva o lote direto no disco
        vetores_disco[i:fim] = embeddings_lote
        
        # Força o sistema a salvar no disco imediatamente
        vetores_disco.flush() 
        
        # Limpeza agressiva após CADA lote
        del textos_lote, embeddings_lote
        gc.collect()
        if torch.cuda.is_available(): torch.cuda.empty_cache()

    # ==========================================
    # A HORA DA VERDADE: MATAR A IA
    # ==========================================
    print("\n🧹 5. Geração concluída. Destruindo a IA para liberar memória...")
    del modelo
    del textos
    gc.collect()
    if torch.cuda.is_available(): torch.cuda.empty_cache()

    # ==========================================
    # CONSTRUIR O FAISS (Agora que temos RAM livre)
    # ==========================================
    print(f"➕ 6. Construindo o Índice FAISS...")
    index_faiss = faiss.IndexFlatIP(dimensao)
    
    # Como os vetores estão em um Memory-Map, o FAISS lê do disco aos poucos sem estourar a RAM!
    index_faiss.add(vetores_disco)

    print(f"💾 7. Salvando o índice FAISS em: {caminho_faiss}")
    faiss.write_index(index_faiss, caminho_faiss)

    # Limpar arquivo temporário
    del vetores_disco # Fecha o memmap
    if os.path.exists(arquivo_temp):
        os.remove(arquivo_temp)

    tempo_total = time.time() - inicio_tempo
    print(f"🎉 Sucesso total em {tempo_total / 60:.2f} minutos! Fim do problema de memória.")




def construir_faiss_apenas_nomes_em_lotes(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote=100000, batch_size=128):
    print(f"📂 1. Lendo os dados brutos de: {caminho_entrada}")
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        dados = json.load(f)
        
    uris = list(dados.keys())
    
    # ==========================================
    # A ÚNICA MUDANÇA ESTÁ AQUI: APENAS NOME
    # ==========================================
    textos = [str(v.get('name', '')).strip() for v in dados.values()]
    
    total = len(uris)
    
    # 2. Salvar o mapping imediatamente (linha única)
    print(f"💾 2. Salvando mapeamento em: {caminho_mapping}")
    with open(caminho_mapping, 'w', encoding='utf-8') as f:
        json.dump(uris, f, ensure_ascii=False, separators=(',', ':'))

    # Libera o dicionário original da RAM!
    del dados 
    gc.collect()

    print("\n🧠 3. Carregando o modelo...")
    modelo = SentenceTransformer(BGE_MODEL_NAME)
    dimensao = modelo.get_sentence_embedding_dimension()
    
    # Prepara um arquivo NumPy temporário no disco (Memory-Mapped)
    arquivo_temp = f"{caminho_faiss}.tmp_vectors.npy"
    vetores_disco = np.lib.format.open_memmap(arquivo_temp, mode='w+', dtype=np.float32, shape=(total, dimensao))

    print(f"\n🚀 4. Gerando embeddings APENAS NOMES em lotes seguros (Lotes de {tamanho_lote})...")
    inicio_tempo = time.time()
    
    # Processa de 100k em 100k
    for i in range(0, total, tamanho_lote):
        fim = min(i + tamanho_lote, total)
        print(f"   ⏳ Processando lote {i} até {fim}...")
        
        textos_lote = textos[i:fim]
        embeddings_lote = modelo.encode(
            textos_lote, batch_size=batch_size, show_progress_bar=True, normalize_embeddings=True
        )
        
        # Salva o lote direto no disco
        vetores_disco[i:fim] = embeddings_lote
        
        # Força o sistema a salvar no disco imediatamente
        vetores_disco.flush() 
        
        # Limpeza agressiva após CADA lote
        del textos_lote, embeddings_lote
        gc.collect()
        if torch.cuda.is_available(): torch.cuda.empty_cache()

    # ==========================================
    # A HORA DA VERDADE: MATAR A IA
    # ==========================================
    print("\n🧹 5. Geração concluída. Destruindo a IA para liberar memória...")
    del modelo
    del textos
    gc.collect()
    if torch.cuda.is_available(): torch.cuda.empty_cache()

    # ==========================================
    # CONSTRUIR O FAISS (Agora que temos RAM livre)
    # ==========================================
    print(f"➕ 6. Construindo o Índice FAISS...")
    index_faiss = faiss.IndexFlatIP(dimensao)
    
    # Como os vetores estão em um Memory-Map, o FAISS lê do disco aos poucos sem estourar a RAM!
    index_faiss.add(vetores_disco)

    print(f"💾 7. Salvando o índice FAISS em: {caminho_faiss}")
    faiss.write_index(index_faiss, caminho_faiss)

    # Limpar arquivo temporário
    del vetores_disco # Fecha o memmap
    if os.path.exists(arquivo_temp):
        os.remove(arquivo_temp)

    tempo_total = time.time() - inicio_tempo
    print(f"🎉 Sucesso total em {tempo_total / 60:.2f} minutos! FAISS apenas com nomes criado.")
