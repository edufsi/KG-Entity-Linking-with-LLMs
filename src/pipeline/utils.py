import json
import os
import re
from pathlib import Path

import numpy as np
import requests

from config_2016_10 import (
    BGE_MODEL_NAME,
    DEFAULT_ENTITY_JSON,
    DEFAULT_FAISS_PATH,
    DEFAULT_MAPPING_PATH,
    OLLAMA_URL,
)


def carregar_json(caminho):
    with open(caminho, "r", encoding="utf-8") as arquivo:
        return json.load(arquivo)


def carregar_cache_extracoes(caminho_cache):
    cache = {}
    if not caminho_cache:
        return cache

    caminho_cache = Path(caminho_cache)
    if not caminho_cache.exists():
        print(f"Aviso: cache não encontrado em {caminho_cache}. A execução seguirá do zero.")
        return cache

    with open(caminho_cache, "r", encoding="utf-8") as arquivo:
        for i, linha in enumerate(arquivo, start=1):
            if not linha.strip():
                continue
            try:
                item = json.loads(linha)
            except json.JSONDecodeError:
                print(f"Aviso: linha inválida no cache ({caminho_cache}:{i}), ignorando.")
                continue
            if "pergunta" in item:
                cache[item["pergunta"]] = item.get("etapa_1_extracao", {})
    return cache


def carregar_recursos_padrao(config_pipeline):
    from sentence_transformers import SentenceTransformer
    import faiss

    modelo = config_pipeline.get("modelo_encoder", BGE_MODEL_NAME)
    caminho_faiss = config_pipeline.get("caminho_faiss", DEFAULT_FAISS_PATH)
    caminho_mapping = config_pipeline.get("caminho_mapping", DEFAULT_MAPPING_PATH)
    caminho_entidades = config_pipeline.get("caminho_entidades", DEFAULT_ENTITY_JSON)
    device = config_pipeline.get("device")

    print(f"Carregando encoder: {modelo}")
    encoder = SentenceTransformer(modelo, device=device) if device else SentenceTransformer(modelo)

    print(f"Carregando índice FAISS: {caminho_faiss}")
    index_entidades = faiss.read_index(str(caminho_faiss), faiss.IO_FLAG_MMAP)

    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": carregar_json(caminho_mapping),
        "dict_textos_entidades": carregar_json(caminho_entidades),
        "cache_extracoes": carregar_cache_extracoes(config_pipeline.get("usar_cache_de")),
    }


def chamar_llm(prompt, modelo, url=OLLAMA_URL, timeout=120):
    payload = {"model": modelo, "prompt": prompt, "stream": False, "temperature": 0.0}
    try:
        response = requests.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json().get("response", "").strip()
    except Exception as exc:
        print(f"Erro ao chamar o LLM local: {exc}")
        return ""


def extrair_json_seguro(texto_resposta):
    if not texto_resposta:
        return {}

    candidatos = [texto_resposta]
    bloco = re.search(r"```(?:json)?\s*(.*?)```", texto_resposta, flags=re.DOTALL)
    if bloco:
        candidatos.insert(0, bloco.group(1))

    objeto = re.search(r"\{.*\}", texto_resposta, flags=re.DOTALL)
    if objeto:
        candidatos.append(objeto.group(0))

    for candidato in candidatos:
        try:
            return json.loads(candidato.strip())
        except json.JSONDecodeError:
            continue

    return {}


def buscar_faiss(textos, index, lista_uris, encoder, top_k=15):
    if not textos:
        return []

    vetores_busca = encoder.encode(
        textos,
        convert_to_numpy=True,
        normalize_embeddings=True,
    ).astype(np.float32)
    _, indices = index.search(vetores_busca, top_k)

    uris_candidatas = []
    for linha in indices:
        for idx in linha:
            if idx == -1:
                continue
            if idx < 0 or idx >= len(lista_uris):
                continue
            uri = lista_uris[idx]
            if uri not in uris_candidatas:
                uris_candidatas.append(uri)
    return uris_candidatas


def salvar_log_qualitativo(caminho_log, log_item):
    caminho_log = Path(caminho_log)
    if caminho_log.parent:
        caminho_log.parent.mkdir(parents=True, exist_ok=True)

    with open(caminho_log, "a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(log_item, ensure_ascii=False) + os.linesep)


def extrair_uris_curta(texto, candidatos_validos=None):
    padrao_uri = r"((?:dbr|dbo|dbp):[a-zA-Z0-9_\-\(\)\.\,'\+%]+)"
    uris = [uri.strip("',\"") for uri in re.findall(padrao_uri, texto or "")]
    uris = list(dict.fromkeys(uris))
    if candidatos_validos is None:
        return uris
    candidatos_validos = set(candidatos_validos)
    return [uri for uri in uris if uri in candidatos_validos]


def normalizar_entidades_extraidas(entidades_json):
    if not isinstance(entidades_json, list):
        return []

    entidades = []
    for item in entidades_json:
        if not isinstance(item, dict):
            continue
        nome = str(item.get("name", "")).strip()
        descricao = str(item.get("description", "")).strip()
        if not nome and not descricao:
            continue
        entidades.append({"name": nome, "description": descricao})
    return entidades
