import json
import os
import re
from pathlib import Path

from config import (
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

    from pathlib import Path
    import json
    caminho_cache = Path(caminho_cache)
    if not caminho_cache.exists():
        print(f"Aviso: cache não encontrado em {caminho_cache}. A execução seguirá do zero.")
        return cache

    with open(caminho_cache, "r", encoding="utf-8") as arquivo:
        for i, linha in enumerate(arquivo, start=1):
            if not linha.strip(): continue
            try:
                item = json.loads(linha)
            except json.JSONDecodeError:
                continue
            if "pergunta" in item:
                # Mudança Crucial: Salvar o ITEM INTEIRO em vez de só a etapa_1
                cache[item["pergunta"]] = item
    return cache


def carregar_recursos_padrao(config_pipeline):
    modelo = config_pipeline.get("modelo_encoder", BGE_MODEL_NAME)
    
    # Caminhos customizados (Wikidata) ou Padrão (DBpedia)
    caminho_faiss = config_pipeline.get("faiss_path", DEFAULT_FAISS_PATH)
    custom_dict = config_pipeline.get("dict_path")
    if custom_dict:
        caminho_entidades = custom_dict
        caminho_mapping = custom_dict.replace(".json", "_mapping.json")
    else:
        caminho_entidades = DEFAULT_ENTITY_JSON
        caminho_mapping = DEFAULT_MAPPING_PATH
        
    device = config_pipeline.get("device")

    for descricao, caminho in (
        ("indice FAISS", caminho_faiss),
        ("mapping de URIs", caminho_mapping),
        ("JSON de entidades", caminho_entidades),
    ):
        if not Path(caminho).exists():
            raise FileNotFoundError(
                f"Arquivo de {descricao} nao encontrado em: {caminho}. "
                "Prepare os indices primeiro."
            )

    from sentence_transformers import SentenceTransformer
    import faiss  # Necessário importar o faiss aqui para setar o nprobe depois

    print(f"Carregando encoder: {modelo}")
    encoder = SentenceTransformer(modelo, device=device) if device else SentenceTransformer(modelo)

    print(f"Carregando índice FAISS: {caminho_faiss}")
    caminho_ivfdata = config_pipeline.get("caminho_faiss_ivfdata") or config_pipeline.get("caminho_ivfdata")


    print(caminho_ivfdata)
    print(caminho_faiss)
    try:
        # Usa a sua função existente e robusta do retrieval.dense
        from src.retrieval.dense import carregar_indice_faiss
        index_entidades = carregar_indice_faiss(caminho_faiss, caminho_ivfdata)
    except Exception as exc:
        print(f"Aviso: Erro ao carregar via src.retrieval.dense: {exc}. Usando fallback.")
        index_entidades = faiss.read_index(str(caminho_faiss), faiss.IO_FLAG_MMAP)

    # 🌟 MUDANÇA CRUCIAL: Configurar o nprobe para buscas em IVF
    # Recomendação: 64 é um bom equilíbrio inicial. Aumente para 128 ou 256 se o recall estiver baixo.
    nprobe = config_pipeline.get("nprobe", 64)
    try:
        faiss.ParameterSpace().set_index_parameter(index_entidades, "nprobe", nprobe)
        print(f"Parâmetro 'nprobe' do IVF configurado para: {nprobe}")
    except Exception:
        # Se for um índice Flat (como DBpedia talvez seja), ignorar silenciosamente
        pass

    return {
        "encoder": encoder,
        "index_entidades": index_entidades,
        "lista_uris_entidades": carregar_json(caminho_mapping),
        "dict_textos_entidades": carregar_json(caminho_entidades),
        "cache_extracoes": carregar_cache_extracoes(config_pipeline.get("usar_cache_de")),
    }

def chamar_llm(prompt, modelo, url=OLLAMA_URL, timeout=120, exigir_json=True):
    import requests

    payload = {
        "model": modelo, 
        "prompt": prompt, 
        "stream": False, 
        "temperature": 0.0
    }
    
    # 🌟 A MÁGICA: Força o Ollama a travar o modelo no modo JSON puro
    if exigir_json:
        payload["format"] = "json"
        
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

def redimensionar_candidatos_do_cache(candidatos_brutos, k_antigo, k_atual, num_entidades):
    """Fatia a lista de recuperação para se adequar ao novo K, independente do formato do log."""
    if not candidatos_brutos:
        return []

    # 1. Se já for o formato NOVO (Lista de Listas)
    if isinstance(candidatos_brutos[0], list):
        return [sublista[:k_atual] for sublista in candidatos_brutos]
    
    # 2. Se for o formato LEGADO (Lista Plana)
    candidatos_agrupados = []
    for i in range(num_entidades):
        inicio = i * k_antigo
        fim = inicio + k_atual
        
        # Pega a fatia pertencente à entidade I, mas apenas até o k_atual
        fatia = candidatos_brutos[inicio:fim]
        candidatos_agrupados.append(fatia)
        
    return candidatos_agrupados



def buscar_faiss(textos, index, lista_uris, encoder, top_k=15):
    import numpy as np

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
    # 🌟 MUDANÇA AQUI: Adicionado wd, wdt, p, ps e pq ao Regex
    padrao_uri = r"((?:dbr|dbo|dbp|dbc|wd|wdt|p|ps|pq):[a-zA-Z0-9_\-\(\)\.\,'\+%]+)"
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
        
        # Tenta pegar a descrição nova, se não achar, cai pro fallback da antiga
        descricao = str(item.get("expanded_description", item.get("description", ""))).strip()
        
        # Puxa os termos relacionados (se houverem)
        termos_relacionados = item.get("related_terms", [])
        if not isinstance(termos_relacionados, list):
            termos_relacionados = []
            
        if not nome and not descricao:
            continue
            
        entidades.append({
            "name": nome, 
            "description": descricao, 
            "related_terms": termos_relacionados
        })
        
    return entidades
