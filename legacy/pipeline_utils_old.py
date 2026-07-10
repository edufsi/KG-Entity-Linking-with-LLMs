import json
from logging import config
import faiss
import re
import requests
import numpy as np
from sentence_transformers import SentenceTransformer
import os

OLLAMA_URL = "http://localhost:11434/api/generate"

def carregar_recursos_padrao(config):
    """Carrega tudo que é padrão. Se caminho_cache for passado, tenta carregar o log anterior."""
    print("📥 [Utils] Carregando modelo BGE...")
    encoder = SentenceTransformer('BAAI/bge-base-en-v1.5', device='cuda')

    print("📥 [Utils] Carregando FAISS...")
    index_entidades = faiss.read_index("dbpedia_bge_index.faiss", faiss.IO_FLAG_MMAP)
    with open("dbpedia_bge_mapping.json", 'r', encoding='utf-8') as f:
        lista_uris_entidades = json.load(f)

    with open("data/entities/entidades_e_classes_para_biencoder.json", 'r', encoding='utf-8') as f:
        dict_textos = json.load(f)

    cache_extracoes = {}
    caminho_cache = config.get("usar_cache_de")
    
    if caminho_cache:
        if os.path.exists(caminho_cache):
            print(f"📥 [Utils] Lendo CACHE histórico de: {caminho_cache}")
            with open(caminho_cache, 'r', encoding='utf-8') as f:
                for linha in f:
                    if linha.strip():
                        item = json.loads(linha)
                        if "pergunta" in item:
                            cache_extracoes[item["pergunta"]] = item.get("etapa_1_extracao", {})
            print(f"✅ [Utils] Cache ativado: {len(cache_extracoes)} perguntas carregadas.")
        else:
            print(f"⚠️ [Aviso] Você pediu para usar o cache '{caminho_cache}', mas ele NÃO EXISTE. Gerando do zero!")
    else:
        print("ℹ️ [Utils] Cache desativado para esta execução.")
    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": lista_uris_entidades,
        "dict_textos_entidades": dict_textos,
        "cache_extracoes": cache_extracoes
    }

def chamar_llama(prompt, modelo="gemma3:12b"):
    payload = {"model": modelo, "prompt": prompt, "stream": False, "temperature": 0.0}
    try:
        response = requests.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()['response'].strip()
    except Exception as e:
        print(f"❌ Erro no Ollama: {e}")
        return ""

def extrair_json_seguro(texto_resposta):
    # (Sua lógica de limpeza e extração de JSON exata aqui)
    # ...
    # (Mantido idêntico ao seu script original para manter a segurança)
    pass # [Substitua pela sua função inteira de regex e parse]

def buscar_faiss(textos, index, lista_uris, encoder, top_k=15):
    uris_candidatas = []
    if not textos: return uris_candidatas
    vetores_busca = encoder.encode(textos, convert_to_numpy=True, normalize_embeddings=True).astype(np.float32)
    distancias, indices = index.search(vetores_busca, top_k)
    
    for i in range(len(textos)):
        for j in range(top_k):
            idx = indices[i][j]
            if idx == -1: continue
            uri = lista_uris[idx]
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
    return uris_candidatas

def salvar_log_qualitativo(nome_script, log_item):
    arquivo_log = f"log_qualitativo_{nome_script}.jsonl"
    try:
        with open(arquivo_log, "a", encoding="utf-8") as f_log:
            f_log.write(json.dumps(log_item, ensure_ascii=False) + "\n")
    except Exception as e:
        pass