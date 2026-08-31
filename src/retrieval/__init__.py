__all__ = ["carregar_indice_faiss", "buscar_faiss", "buscar_bm25", "carregar_indice_bm25"]


def __getattr__(name):
    if name in {"carregar_indice_faiss", "buscar_faiss"}:
        from .dense import carregar_indice_faiss, buscar_faiss

        return {
            "carregar_indice_faiss": carregar_indice_faiss,
            "buscar_faiss": buscar_faiss,
        }[name]

    if name in {"buscar_bm25", "carregar_indice_bm25"}:
        from .bm25 import buscar_bm25, carregar_indice_bm25

        return {
            "buscar_bm25": buscar_bm25,
            "carregar_indice_bm25": carregar_indice_bm25,
        }[name]

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
