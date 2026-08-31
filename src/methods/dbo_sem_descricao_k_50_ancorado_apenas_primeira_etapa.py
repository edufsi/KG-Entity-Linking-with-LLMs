from src.methods import dbo_variants as base


def describe_myself():
    return {
        "nome_pipeline": "DBO Descricao Entidade e Descricao (FAISS Ancorado)",
        "detalhes_metodologia": "...",
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 20,          # Seu K atual (novo) para o FAISS
        "usar_cache_de": "resultados/logs_antigos/log_k50.jsonl", # O arquivo de onde puxar
        "k_antigo_cache": 50,       # O K que foi usado quando esse cache foi gerado!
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
    return base.executar_com_faiss_apenas_primeira_etapa(
        pergunta,
        recursos,
        describe_myself(),
        base.PROMPT_EXTRACAO_SEM_DESCRICAO,
        _montar_candidatos,
    )
