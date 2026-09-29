import os
import sys
import time
import json
import faiss
import numpy as np
import argparse
import requests
from sentence_transformers import SentenceTransformer

# Remove avisos do HuggingFace/Tokenizers
os.environ["TOKENIZERS_PARALLELISM"] = "false"

def buscar_labels_wikidata_api(uris):
    """Bate na API da Wikidata para traduzir Q-Nodes para nomes reais sem consumir RAM."""
    q_ids = []
    
    # Limpeza robusta para encontrar o "Q..." ou "P..."
    for uri in uris:
        clean = str(uri).replace("<", "").replace(">", "").replace('"', '').strip()
        
        if "wikidata.org/entity/" in clean:
            q_ids.append(clean.split("/")[-1])
        elif "wikidata.org/prop/direct/" in clean:
            q_ids.append(clean.split("/")[-1])
        elif clean.startswith("wd:"): 
            q_ids.append(clean.split(":")[1])
        elif clean.startswith("wdt:"): 
            q_ids.append(clean.split(":")[1])
        elif clean.startswith("Q") or clean.startswith("P"): 
            q_ids.append(clean)

    if not q_ids: 
        return {}

    q_ids = list(set(q_ids))[:50]
    
    url = "https://www.wikidata.org/w/api.php"
    params = {
        "action": "wbgetentities",
        "ids": "|".join(q_ids),
        "languages": "en",
        "format": "json",
        "props": "labels|descriptions"
    }
    
    # 🌟 O SEGREDO PARA NÃO SER BLOQUEADO PELA WIKIDATA
    headers = {
        "User-Agent": "ResearchScript_EntityLinking/1.0 (https://github.com/seu-perfil) Python-requests/2.x"
    }
    
    mapa_labels = {}
    try:
        res = requests.get(url, params=params, headers=headers)
        res.raise_for_status() # Força erro se der 403 Forbidden
        dados_json = res.json()
        
        for q_id, data in dados_json.get("entities", {}).items():
            label = data.get("labels", {}).get("en", {}).get("value", "Sem label")
            desc = data.get("descriptions", {}).get("en", {}).get("value", "Sem desc")
            
            label_formatada = f"{label} ({desc})"
            
            # Cobre todas as formas possíveis que podem estar no seu _mapping.json
            mapa_labels[f"wd:{q_id}"] = label_formatada
            mapa_labels[f"wdt:{q_id}"] = label_formatada
            mapa_labels[q_id] = label_formatada
            mapa_labels[f"http://www.wikidata.org/entity/{q_id}"] = label_formatada
            
    except Exception as e:
        print(f"⚠️ Erro ao consultar API da Wikidata: {e}")
        
    return mapa_labels


def main():
    parser = argparse.ArgumentParser(description="Console interativo FAISS")
    parser.add_argument("--faiss_completo", required=True)
    parser.add_argument("--map_completo", required=True)
    parser.add_argument("--faiss_nomes", required=True)
    parser.add_argument("--map_nomes", required=True)
    parser.add_argument("--nprobe", type=int, default=256)
    args = parser.parse_args()

    print("\n🧠 1. Carregando Encoder BGE-1.5...")
    encoder = SentenceTransformer("BAAI/bge-base-en-v1.5")

    print("\n📚 2. Carregando Listas de Mapeamento (JSON)...")
    with open(args.map_completo, 'r', encoding='utf-8') as f:
        map_completo = json.load(f)
    with open(args.map_nomes, 'r', encoding='utf-8') as f:
        map_nomes = json.load(f)

    print("\n🗄️ 3. Carregando Índices FAISS na RAM (Aguarde)...")
    idx_completo = faiss.read_index(args.faiss_completo)
    faiss.ParameterSpace().set_index_parameter(idx_completo, "nprobe", args.nprobe)
    
    idx_nomes = faiss.read_index(args.faiss_nomes)
    faiss.ParameterSpace().set_index_parameter(idx_nomes, "nprobe", args.nprobe)

    print(f"✅ Prontinho! Base Completa: {idx_completo.ntotal} | Base Nomes: {idx_nomes.ntotal}")
    print("=" * 80)
    print("Digite a sua busca (ou 'sair' para encerrar).")
    print("DICA: Tente digitar com e sem o prefixo do BGE para ver a diferença!")
    
    while True:
        query = input("\n🔎 Buscar por: ").strip()
        if query.lower() in ['sair', 'exit', 'quit']:
            break
        if not query:
            continue
            
        # Vetoriza a busca (Normalizada, como manda o figurino)
        t0 = time.time()
        vetor = encoder.encode([query], convert_to_numpy=True, normalize_embeddings=True).astype(np.float32)
        
        # Busca em ambos
        dist_c, indices_c = idx_completo.search(vetor, 10)
        dist_n, indices_n = idx_nomes.search(vetor, 10)
        
        uris_c = [map_completo[i] for i in indices_c[0] if i != -1]
        uris_n = [map_nomes[i] for i in indices_n[0] if i != -1]
        
        # Pega as descrições online
        print("⏳ Consultando Wikidata API para traduzir IDs...")
        todas_uris = list(set(uris_c + uris_n))
        dicionario_api = buscar_labels_wikidata_api(todas_uris)
        
        tempo = time.time() - t0
        
        print("\n" + "="*80)
        print(f"⏱️ Busca concluída em {tempo:.2f} segundos (nprobe={args.nprobe})")
        print("="*80)
        
        print("\n🟢 RESULTADOS: ÍNDICE COMPLETO (NOME + DESCRIÇÃO)")
        for i, (uri, dist) in enumerate(zip(uris_c, dist_c[0]), 1):
            label = dicionario_api.get(uri, "Desconhecido")
            print(f"  {i}. [{dist:.4f}] {uri} -> {label}")
            
        print("\n🔵 RESULTADOS: ÍNDICE APENAS NOMES")
        for i, (uri, dist) in enumerate(zip(uris_n, dist_n[0]), 1):
            label = dicionario_api.get(uri, "Desconhecido")
            print(f"  {i}. [{dist:.4f}] {uri} -> {label}")
        print("="*80)

if __name__ == "__main__":
    main()


"""
python scripts/faiss_wikidata_teste_manual.py --faiss_completo /mnt/e/data/indexes/wikidata-2019/wikidata_2019_entities_faiss.faiss --map_completo /mnt/e/data/indexes/wikidata-2019/wikidata_2019_entities_mapping.json --faiss_nomes /mnt/e/data/indexes/wikidata-2019/wikidata_2019_entities_nomes_faiss.faiss --map_nomes /mnt/e/data/indexes/wikidata-2019/wikidata_2019_entities_mapping.json

"""