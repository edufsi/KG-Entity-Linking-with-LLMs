import json
import faiss
import numpy as np
import torch
from sentence_transformers import SentenceTransformer

def gerar_faiss_relacoes(caminho_json, caminho_index_faiss):
    print("📥 Carregando JSON de relações...")
    with open(caminho_json, 'r', encoding='utf-8') as f:
        relacoes_dict = json.load(f)
    
    uris = list(relacoes_dict.keys())
    textos_limpos = list(relacoes_dict.values()) # É ISSO que a rede neural vai ler!
    
    print("🧠 Gerando embeddings para as relações (Isso levará poucos segundos)...")
    modelo = SentenceTransformer('all-MiniLM-L6-v2')
    embeddings = modelo.encode(textos_limpos, show_progress_bar=True, convert_to_numpy=True)
    
    print("🏗️ Construindo o índice FAISS...")
    dimensao = embeddings.shape[1] # 384
    
    faiss.normalize_L2(embeddings) 
    index = faiss.IndexFlatIP(dimensao) # IndexFlatIP puro, sem SQ8, para máxima precisão!
    index.add(embeddings)
    
    print("💾 Salvando o arquivo binário do FAISS...")
    faiss.write_index(index, caminho_index_faiss)
    
    # Nota: Não precisamos salvar outra lista de URIs, 
    # pois a ordem já está garantida nas chaves do JSON salvo no Passo 1!
    
    print("🎉 FAISS de Relações gerado com sucesso!")

# Execute:
gerar_faiss_relacoes("lista_uris_relacoes.json", "dbpedia_relations.faiss")