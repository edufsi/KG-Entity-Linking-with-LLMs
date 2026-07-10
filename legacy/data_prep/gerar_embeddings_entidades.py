import json
import faiss
import numpy as np
import torch
import gc
from sentence_transformers import SentenceTransformer

def gerar_banco_faiss_massivo(caminho_json, caminho_index_faiss):
    print("📥 Carregando JSON de entidades na memória...")
    with open(caminho_json, 'r', encoding='utf-8') as f:
        entidades_dict = json.load(f)
    
    uris = list(entidades_dict.keys())
    labels = list(entidades_dict.values())
    total_entidades = len(labels)
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"🚀 Iniciando modelo no dispositivo: {device}")
    modelo = SentenceTransformer('all-MiniLM-L6-v2', device=device)
    
    dimensao = 384
    
    # ---------------------------------------------------------
    # TRUQUE DE ENGENHARIA 1: Índice SQ8 (Compressão de 8-bits)
    # ---------------------------------------------------------
    print("⚙️ Criando índice FAISS com Compressão SQ8...")
    # O "SQ8" reduz o tamanho da RAM em 75%
    index = faiss.index_factory(dimensao, "SQ8", faiss.METRIC_INNER_PRODUCT)
    
    # O SQ8 precisa de uma pequena amostra para "aprender" como comprimir os dados
    print("🎓 Treinando o compressor do FAISS com uma amostra de 50.000 entidades...")
    amostra_treino = modelo.encode(labels[:50000], batch_size=256, convert_to_numpy=True)
    faiss.normalize_L2(amostra_treino)
    index.train(amostra_treino)
    
    # Limpando a RAM
    del amostra_treino
    gc.collect()

    # ---------------------------------------------------------
    # TRUQUE DE ENGENHARIA 2: Chunking (Processamento em Lotes)
    # ---------------------------------------------------------
    tamanho_lote = 500_000
    
    print(f"🧠 Gerando embeddings para {total_entidades} entidades em lotes...")
    for i in range(0, total_entidades, tamanho_lote):
        fim = min(i + tamanho_lote, total_entidades)
        print(f"   -> Processando lote {i} a {fim}...")
        
        # Pega apenas um pedaço dos textos
        textos_lote = labels[i:fim]
        
        # Gera os embeddings apenas daquele lote
        embeddings_lote = modelo.encode(
            textos_lote, 
            batch_size=512, # Pode manter alto pois o lote já limita o peso
            show_progress_bar=False, 
            convert_to_numpy=True
        )
        
        # Normaliza e adiciona ao banco
        faiss.normalize_L2(embeddings_lote)
        index.add(embeddings_lote)
        
        # Libera a memória RAM IMEDIATAMENTE antes do próximo loop
        del embeddings_lote
        del textos_lote
        gc.collect()
        
    # ---------------------------------------------------------
    print("🏗️ Construindo o índice FAISS...")
    print("💾 Salvando o arquivo binário do FAISS no disco...")
    faiss.write_index(index, caminho_index_faiss)
    
    with open("lista_uris_ordenada.json", 'w', encoding='utf-8') as f:
        json.dump(uris, f)
        
    print("🎉 Grafo vetorizado e salvo com sucesso!")

# Uso:
gerar_banco_faiss_massivo("entidades_limpas.json", "dbpedia_entities.faiss")