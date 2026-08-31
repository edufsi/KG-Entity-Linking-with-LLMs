from src.methods import dbo_variants as base

def describe_myself():
    return {
        "nome_pipeline": "DBO Hibrido: Nome (25) + Nome_Desc (25)",
        "detalhes_metodologia": (
            "Faz duas buscas FAISS por conceito (uma só nome, outra nome+desc). "
            "Funde as listas entidade por entidade garantindo K máximo de 50."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss_nome": 25,
        "top_k_faiss_nome_descricao": 25,
        "usar_cache_de": None, # <- CRÍTICO: Desabilitar para forçar o FAISS novo
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            "filtragem": base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        },
    }

def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())

def _montar_candidatos(entidades, recursos, config):
    textos_nome = [base.montar_texto_nome(entidade) for entidade in entidades]
    textos_nome_descricao = [base.montar_texto_nome_descricao(entidade) for entidade in entidades]

    # Busca 1 (Retorna Lista de Listas)
    candidatos_nome = base.buscar_por_textos(
        textos_nome, recursos, config["top_k_faiss_nome"]
    )
    
    # Busca 2 (Retorna Lista de Listas)
    candidatos_nome_descricao = base.buscar_por_textos(
        textos_nome_descricao, recursos, config["top_k_faiss_nome_descricao"]
    )
    
    cand_fundidos = []
    
    # Pareia as sublistas entidade por entidade
    for l1, l2 in zip(candidatos_nome, candidatos_nome_descricao):
        # Intercala as listas para que a avaliação @K seja justa (1 do nome, 1 do nome+desc...)
        # Se só concatenar (l1 + l2), as URIs do Nome+Desc vão ficar lá pro @26 em diante!
        lista_intercalada = [val for pair in zip(l1, l2) for val in pair]
        
        # Desduplica mantendo a ordem de prioridade
        lista_desduplicada = list(dict.fromkeys(lista_intercalada))
        cand_fundidos.append(lista_desduplicada)

    return cand_fundidos

def executar_pipeline(pergunta, recursos):
    return base.executar_com_faiss(
        pergunta,
        recursos,
        describe_myself(),
        base.PROMPT_EXTRACAO_COM_DESCRICAO,
        base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        _montar_candidatos,
    )