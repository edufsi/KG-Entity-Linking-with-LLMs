from src.methods import dbo_variants as base

def describe_myself():
    return {
        "nome_pipeline": "DBO Descricao Apenas Nome K=50 (Apenas Recuperacao)",
        "detalhes_metodologia": (
            "Avaliacao focada em Recall. O LLM extrai conceitos com descricoes hipoteticas, "
            "mas a busca FAISS usa SOMENTE O NOME de cada conceito para evitar drift semantico. "
            "A filtragem (Etapa 3) foi pulada."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 50,
        "usar_cache_de": None, # CRÍTICO: None para forçar a nova busca com K=50
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            "filtragem": None, # Sem filtragem
        },
    }

def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())

def _montar_candidatos(entidades, recursos, config):
    # A mágica acontece aqui: monta o texto SÓ com o nome, ignorando a descrição
    textos = [base.montar_texto_nome(entidade) for entidade in entidades]
    return base.buscar_por_textos(textos, recursos, config["top_k_faiss"])

def executar_pipeline(pergunta, recursos):
    config = describe_myself()
    
    # Chama a função que aborta antes do LLM 2
    return base.executar_com_faiss_apenas_primeira_etapa(
        pergunta,
        recursos,
        config,
        config["prompts_utilizados"]["extracao"],
        _montar_candidatos,
    )