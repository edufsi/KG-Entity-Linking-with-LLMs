import os
import faiss
import numpy as np
import glob
import time
from tqdm import tqdm

DIMENSAO = 768
NLIST = 8192
PASTA_TEMP = "/mnt/d/temp_embeddings" # Lendo os embeddings crus do HD (Leitura é rápido)

# GRAVANDO O ÍNDICE NO SSD (Disco C:) PARA FUGIR DO GARGALO MECÂNICO
ARQUIVO_DISCO = "/mnt/c/Users/Eduardo/index_data.ivfdata"
ARQUIVO_FAISS = "/mnt/c/Users/Eduardo/meu_indice.faiss"

TAMANHO_TREINO = 325_000

print("📦 1. Configurando FAISS com Quantização SQ8 (Economia de Espaço!)...")
quantizer = faiss.IndexFlatIP(DIMENSAO)

# A MÁGICA ACONTECE AQUI: Usando QT_8bit para reduzir 130GB para ~32GB
index_faiss = faiss.IndexIVFScalarQuantizer(
    quantizer, 
    DIMENSAO, 
    NLIST, 
    faiss.ScalarQuantizer.QT_8bit, 
    faiss.METRIC_INNER_PRODUCT
)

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

print("⚡ 3. Treinando FAISS na CPU (Leva cerca de 1 a 3 minutos)...")
# Cria a matriz contígua e no formato exato exigido pelo C++
matriz_treino = np.ascontiguousarray(np.vstack(vetores_treino)[:TAMANHO_TREINO], dtype=np.float32)
del vetores_treino

# Treina diretamente no objeto index_faiss (CPU)
index_faiss.train(matriz_treino)
print("✅ Treinamento concluído!")
del matriz_treino

print("➕ 4. Conectando SSD e Injetando todos os lotes...")
invlists = faiss.OnDiskInvertedLists(index_faiss.nlist, index_faiss.code_size, ARQUIVO_DISCO)
index_faiss.replace_invlists(invlists)

inicio = time.time()
for arq in tqdm(arquivos_npy, desc="Gravando no FAISS", unit=" lote"):
    lote = np.load(arq)
    # Garante que a matriz seja lida em bloco contíguo de memória e tipo correto
    lote = np.ascontiguousarray(lote, dtype=np.float32) 
    index_faiss.add(lote)
    del lote

print(f"💾 5. Salvando estrutura final em {ARQUIVO_FAISS}...")
faiss.write_index(index_faiss, ARQUIVO_FAISS)
print(f"🎉 Processo totalmente concluído em {(time.time()-inicio)/60:.2f} min!")