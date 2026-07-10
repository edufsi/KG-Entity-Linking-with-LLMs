from src.methods import _dbo_variants as base


def describe_myself():
    return {
        "nome_pipeline": "DBO Descricao Nome Mais Descricoes (FAISS Ancorado)",
        "detalhes_metodologia": (
            "O LLM extrai conceitos com descricoes hipoteticas. A recuperacao faz "
            "duas buscas FAISS por conceito: uma com apenas o nome e outra com "
            "nome mais descricao. Os candidatos sao fundidos e desduplicados antes "
            "da filtragem ancorada por LLM."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss_nome": 5,
        "top_k_faiss_nome_descricao": 5,
        "usar_cache_de": "log_qualitativo_pipeline_recuperacao_dbo_descricao_ent_e_descricao_faiss.jsonl",
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            "filtragem": base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        },
    }


def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())


def _montar_candidatos(entidades, recursos, config):
    textos_nome = [base.montar_texto_nome(entidade) for entidade in entidades]
    textos_nome_descricao = [
        base.montar_texto_nome_descricao(entidade)
        for entidade in entidades
    ]

    candidatos_nome = base.buscar_por_textos(
        textos_nome,
        recursos,
        config["top_k_faiss_nome"],
    )
    candidatos_nome_descricao = base.buscar_por_textos(
        textos_nome_descricao,
        recursos,
        config["top_k_faiss_nome_descricao"],
    )
    return list(dict.fromkeys(candidatos_nome + candidatos_nome_descricao))


def executar_pipeline(pergunta, recursos):
    return base.executar_com_faiss(
        pergunta,
        recursos,
        describe_myself(),
        base.PROMPT_EXTRACAO_COM_DESCRICAO,
        base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        _montar_candidatos,
    )
