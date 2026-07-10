import json
from src.common.dbpedia import eh_entidade, eh_relacao, normalizar_uri


def carregar_dataset(caminho_dataset):
    """Lê o arquivo original e devolve uma lista unificada padronizada"""
    with open(caminho_dataset, 'r', encoding='utf-8') as f:
        dados_originais = json.load(f)
        
    dataset_padronizado = []
    for i, item in enumerate(dados_originais):
        uris_cruas = item.get("target_uris", item.get("uris_esperadas", []))
        
        dataset_padronizado.append({
            "id": item.get("id", str(i)),
            "pergunta": item.get("question", item.get("pergunta", "")),
            "uris_esperadas": [normalizar_uri(u) for u in uris_cruas]
        })
        
    return dataset_padronizado
