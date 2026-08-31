from src.methods import dbo_variants as base


def describe_myself():
    return {
        "nome_pipeline": "DBO Descricao Entidade e Descricao (FAISS Ancorado)",
        "detalhes_metodologia": (
            "O LLM extrai conceitos com descricoes hipoteticas. A busca FAISS usa a "
            "concatenacao do nome com a descricao gerada, e a filtragem por LLM usa "
            "os conceitos extraidos como ancora."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 10,
        "top_k_antigo_cache": 50,
        "usar_cache_de": "resultados/semantica_com_descricao_primeira_etapa_k_50_qald9/log_pipeline.jsonl",
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            "filtragem": base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        },
    }


def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())


def _montar_candidatos(entidades, recursos, config):
    textos = [base.montar_texto_nome_descricao(entidade) for entidade in entidades]
    return base.buscar_por_textos(textos, recursos, config["top_k_faiss"])


def executar_pipeline(pergunta, recursos):
    return base.executar_com_faiss(
        pergunta,
        recursos,
        describe_myself(),
        base.PROMPT_EXTRACAO_COM_DESCRICAO,
        base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        _montar_candidatos,
    )
