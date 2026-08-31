import os

# Variáveis de ambiente para evitar brigas entre bibliotecas C++ na CPU
os.environ["OMP_NUM_THREADS"] = "8"
os.environ["MKL_NUM_THREADS"] = "8"
os.environ["KMP_DUPLICATE_LIB_OK"] = "True"

import json
import numpy as np
import faiss
import time
import gc
import torch
import ijson
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5" 

def gerador_de_lotes_json(caminho_entrada, tamanho_lote):
    uris, textos = [], []
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        for uri, item in ijson.kvitems(f, ''):
            uris.append(uri)
            
            if isinstance(item, dict):
                nome = item.get('name', '').strip()
                desc = item.get('description', '').strip()
                texto_limpo = f"{nome}: {desc}" if desc else nome
                textos.append(texto_limpo)
            else:
                textos.append(str(item))

            if len(uris) == tamanho_lote:
                yield uris, textos
                uris, textos = [], []
    if uris:
        yield uris, textos

def construir_faiss_ivf_disco(caminho_entrada, caminho_mapping, caminho_faiss, arquivo_dados_disco, tamanho_lote=100000, batch_size=256):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"⚡ Dispositivo detectado para Embeddings: {device.upper()}")
    
    print("🧠 1. Carregando o modelo de linguagem na GPU...")
    # Se quiser testar o ganho de velocidade FP16 depois, adicione: model_kwargs={"torch_dtype": torch.float16}
    modelo = SentenceTransformer(BGE_MODEL_NAME, device=device)
    dimensao = modelo.get_sentence_embedding_dimension() # 768
    
    print("\n📦 2. Configurando a estrutura do FAISS...")
    nlist = 8192  
    quantizer = faiss.IndexFlatIP(dimensao)
    index_faiss = faiss.IndexIVFFlat(quantizer, dimensao, nlist, faiss.METRIC_INNER_PRODUCT)
    index_faiss.verbose = True 
    
    print(f"\n🚀 3. Iniciando processamento streaming (Lotes de {tamanho_lote})...")
    inicio_tempo = time.time()
    
    total_processado = 0
    primeiro_lote = True
    treinado = False
    
    tamanho_treino_necessario = 325_000 
    vetores_para_treino = []
    qnt_treino_acumulado = 0

    pbar = tqdm(desc="Vetorizando Entidades", unit=" itens", total=None)

    # OTIMIZAÇÃO: Abrir o arquivo UMA ÚNICA VEZ
    with open(caminho_mapping, 'w', encoding='utf-8') as f_mapping:
        f_mapping.write('[')

        for uris_lote, textos_lote in gerador_de_lotes_json(caminho_entrada, tamanho_lote):
            # Grava no arquivo aberto
            for i, uri in enumerate(uris_lote):
                prefixo = "" if primeiro_lote and i == 0 else ","
                f_mapping.write(f'{prefixo}"{uri}"')
            primeiro_lote = False

            embeddings_lote = modelo.encode(
                textos_lote, batch_size=batch_size, show_progress_bar=False, normalize_embeddings=True
            )
            
            # FASE DE TREINAMENTO
            if not treinado:
                vetores_para_treino.append(embeddings_lote)
                qnt_treino_acumulado += len(embeddings_lote)
                
                pbar.write(f"   📊 Acumulando para treino... {qnt_treino_acumulado}/{tamanho_treino_necessario}")
                
                if qnt_treino_acumulado >= tamanho_treino_necessario:
                    pbar.write("\n   ⚙️ PREPARANDO TREINO: Limpando VRAM e Memória...")
                    
                    matriz_treino = np.vstack(vetores_para_treino).astype(np.float32)
                    del vetores_para_treino
                    
                    # Força a limpeza brutal do lixo antes de treinar
                    gc.collect()
                    if torch.cuda.is_available(): 
                        torch.cuda.empty_cache()
                    
                    pbar.write("   ⚡ TREINANDO O ÍNDICE NA CPU (Multi-core ativado)...")
                    
                    pbar.write(f"🔍 Threads ativas do FAISS antes do treino: {faiss.omp_get_max_threads()}")

                    faiss.omp_set_num_threads(8)
                    pbar.write(f"🔍 Threads ativas do FAISS após forçar para 8: {faiss.omp_get_max_threads()}")
                    
                    # Inicia o treinamento (isso deve levar de 2 a 5 minutos na CPU para 325k vetores)
                    index_faiss.train(matriz_treino)
                    
                    pbar.write("   ✅ FAISS Treinado com Sucesso!")
                    
                    invlists = faiss.OnDiskInvertedLists(index_faiss.nlist, index_faiss.code_size, arquivo_dados_disco)
                    index_faiss.replace_invlists(invlists)
                    
                    pbar.write("   ➕ Injetando lote de treino direto no SSD...")
                    index_faiss.add(matriz_treino)
                    
                    treinado = True
                    del matriz_treino
                    gc.collect()
            else:
                # Já está treinado: apenas injeta no SSD
                index_faiss.add(embeddings_lote)
            
            total_processado += len(uris_lote)
            pbar.update(len(uris_lote))
            
            del uris_lote, textos_lote, embeddings_lote
            gc.collect()
            if torch.cuda.is_available(): torch.cuda.empty_cache()

        f_mapping.write(']') # Fecha o array JSON no final

    pbar.close()

    print("\n🧹 4. Liberando memória...")
    del modelo
    gc.collect()
    if torch.cuda.is_available(): torch.cuda.empty_cache()

    print(f"💾 5. Salvando a estrutura do índice em: {caminho_faiss}")
    faiss.write_index(index_faiss, caminho_faiss)

    tempo_total = time.time() - inicio_tempo
    print(f"🎉 Sucesso total! {total_processado} entidades geradas no disco em {tempo_total / 3600:.2f} horas.")