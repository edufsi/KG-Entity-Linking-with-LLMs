from numpy.strings import index

import faiss
from typing import Optional
import numpy as np

_KEEPALIVE_INVLISTS = []


def carregar_indice_faiss(caminho_faiss: str, caminho_ivfdata: Optional[str] = None, mmap: bool = True):
    """Carrega um índice FAISS do disco. Suporta índices IVF com OnDiskInvertedLists.

    Args:
        caminho_faiss: caminho para o arquivo .faiss
        caminho_ivfdata: caminho para o arquivo de inverted lists (.ivfdata) quando aplicável
        mmap: se True, utiliza leitura mmap quando possível
    Returns:
        objeto FAISS index pronto para busca
    """
    if not caminho_faiss:
        raise ValueError("caminho_faiss vazio")

    caminho_faiss = str(caminho_faiss)
    io_flag = faiss.IO_FLAG_MMAP if mmap else 0
    index = faiss.read_index(caminho_faiss, io_flag)

    # Se foi fornecido um arquivo de inverted lists, conecte-o ao índice
    caminho_ivfdata = caminho_ivfdata or None
    if not caminho_ivfdata:
        # Tenta detecção automática: <prefix>.ivfdata ou substitui .faiss por .ivfdata
        if caminho_faiss.endswith('.faiss'):
            candidate = caminho_faiss[:-6] + '.ivfdata'
            import os
            if os.path.exists(candidate):
                caminho_ivfdata = candidate
        else:
            candidate = caminho_faiss + '.ivfdata'
            import os
            if os.path.exists(candidate):
                caminho_ivfdata = candidate

    if caminho_ivfdata and hasattr(index, 'replace_invlists'):
        caminho_ivfdata = str(caminho_ivfdata)
        invlists = faiss.OnDiskInvertedLists(index.nlist, index.code_size, caminho_ivfdata)
        index.replace_invlists(invlists)
        
        # 🌟 ADICIONA NA LISTA GLOBAL AO INVÉS DE TENTAR INJETAR NO OBJETO
        _KEEPALIVE_INVLISTS.append(invlists)
        
    return index


def buscar_faiss(textos, index, lista_uris, encoder, top_k=15):
    """Executa busca FAISS em uma lista de textos usando o encoder fornecido.

    Retorna uma lista única de URIs candidatos na ordem de descoberta.
    """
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


__all__ = ["carregar_indice_faiss", "buscar_faiss"]
