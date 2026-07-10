from src.methods import _dbo_variants as base


def describe_myself():
    return {
        "nome_pipeline": "DBO Descricao Apenas Nome (FAISS Ancorado)",
        "detalhes_metodologia": (
            "O LLM extrai conceitos com descricoes hipoteticas, mas a busca FAISS "
            "usa somente o nome de cada conceito. A filtragem permanece ancorada "
            "nos conceitos e descricoes extraidos."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 8,
        "usar_cache_de": "log_qualitativo_pipeline_recuperacao_dbo_descricao_ent_e_descricao_faiss.jsonl",
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            "filtragem": base.PROMPT_FILTRAGEM_ANCORADA_COM_DESCRICAO,
        },
    }


def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())


def _montar_candidatos(entidades, recursos, config):
    textos = [base.montar_texto_nome(entidade) for entidade in entidades]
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
