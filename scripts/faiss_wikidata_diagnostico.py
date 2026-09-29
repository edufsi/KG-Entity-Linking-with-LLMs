import faiss
import json
import numpy as np
from sentence_transformers import SentenceTransformer

# 1. Carregue o modelo
encoder = SentenceTransformer("BAAI/bge-base-en-v1.5")
vetor_somalia = encoder.encode(["Somalia"], normalize_embeddings=True).astype(np.float32)

# 2. Carregue o FAISS puro
caminho_faiss = "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_entities_nomes_faiss.faiss" # Ajuste se necessário
index = faiss.read_index(caminho_faiss)
faiss.ParameterSpace().set_index_parameter(index, "nprobe", 256)

# 3. Carregue a lista de URIs original
caminho_map = "/mnt/e/data/indexes/wikidata-2019/wikidata_2019_entities_mapping.json"
with open(caminho_map, 'r') as f:
    lista_uris = json.load(f)

# 4. Busque!
_, indices = index.search(vetor_somalia, 5)

print("\n🔍 DIAGNÓSTICO DO BURACO NEGRO:")
print(f"O FAISS achou os IDs físicos: {indices[0]}")

print("E a sua lista converteu para:")
for i, idx in enumerate(indices[0]):
    uri_errada = lista_uris[idx]
    print(f"{i+1}. FAISS ID: {idx} -> URI Mapeada: {uri_errada}")