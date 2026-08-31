from src.methods import dbo_variants as base


def describe_myself():
    return {
        "nome_pipeline": "DBO Sem Descricao K=10 (FAISS Ancorado)",
        "detalhes_metodologia": (
            "O LLM extrai apenas nomes de entidades, classes e conceitos, sem "
            "descricoes. A busca FAISS usa esses nomes com top_k=8 e a filtragem "
            "por LLM usa a lista de nomes extraidos como ancora."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 10,
        "top_k_antigo_cache": 50,
        "usar_cache_de": "resultados/semantica_sem_descricao_primeira_etapa_k_50/log_pipeline.jsonl",
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_SEM_DESCRICAO,
            "filtragem": base.PROMPT_FILTRAGEM_ANCORADA_SEM_DESCRICAO,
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
        base.PROMPT_EXTRACAO_SEM_DESCRICAO,
        base.PROMPT_FILTRAGEM_ANCORADA_SEM_DESCRICAO,
        _montar_candidatos,
    )
