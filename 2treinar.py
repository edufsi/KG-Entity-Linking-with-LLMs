import os
import faiss
import numpy as np
import glob
import time
from tqdm import tqdm

DIMENSAO = 768
NLIST = 8192
PASTA_TEMP = "/mnt/d/temp_embeddings" # Pasta onde vamos guardar os lotes
ARQUIVO_DISCO = "/mnt/d/index_data.ivfdata"
ARQUIVO_FAISS = "/mnt/d/meu_indice.faiss"
TAMANHO_TREINO = 325_000

print("📦 1. Configurando FAISS...")
quantizer = faiss.IndexFlatIP(DIMENSAO)
index_faiss = faiss.IndexIVFFlat(quantizer, DIMENSAO, NLIST, faiss.METRIC_INNER_PRODUCT)

print("🔍 2. Carregando dados para treinamento (RAM)...")
arquivos_npy = sorted(
    glob.glob(f"{PASTA_TEMP}/lote_*.npy"), 
    key=lambda x: int(os.path.basename(x).replace('lote_', '').replace('.npy', ''))
)

vetores_treino = []
acumulado = 0

for arq in arquivos_npy:
    matriz = np.load(arq)
    vetores_treino.append(matriz)
    acumulado += len(matriz)
    if acumulado >= TAMANHO_TREINO:
        break

matriz_treino = np.vstack(vetores_treino)[:TAMANHO_TREINO] # Pega exatamente o limite
del vetores_treino

print("⚡ 3. Treinando FAISS na GPU (ISSO SERÁ INSTANTÂNEO!)...")
res = faiss.StandardGpuResources()
index_gpu = faiss.index_cpu_to_gpu(res, 0, index_faiss)

index_gpu.train(matriz_treino) # A mágica acontece aqui sem crashar
print("✅ Treinamento concluído!")

# Tira da GPU e devolve para a CPU
index_faiss = faiss.index_gpu_to_cpu(index_gpu)
del matriz_treino, index_gpu, res

print("➕ 4. Conectando SSD e Injetando todos os lotes...")
invlists = faiss.OnDiskInvertedLists(index_faiss.nlist, index_faiss.code_size, ARQUIVO_DISCO)
index_faiss.replace_invlists(invlists)

inicio = time.time()
for arq in tqdm(arquivos_npy, desc="Gravando no FAISS", unit=" lote"):
    lote = np.load(arq)
    index_faiss.add(lote)
    del lote

print(f"💾 5. Salvando estrutura final em {ARQUIVO_FAISS}...")
faiss.write_index(index_faiss, ARQUIVO_FAISS)
print(f"🎉 Processo totalmente concluído em {(time.time()-inicio)/60:.2f} min!")