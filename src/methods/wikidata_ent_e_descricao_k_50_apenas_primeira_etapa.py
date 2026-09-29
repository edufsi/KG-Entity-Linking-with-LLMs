from src.methods import dbo_variants as base


def describe_myself():
    return {
        "nome_pipeline": "Wikidata Descricao Entidade e Descricao (FAISS Ancorado - IVF)",
        "detalhes_metodologia": (
            "O LLM extrai conceitos com descricoes hipoteticas. A busca FAISS usa a "
            "concatenacao do nome com a descricao gerada no indice IVF da Wikidata. NÃO OCORRE UMA filtragem."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss": 50,
        
        # ==========================================
        # CONFIGURAÇÕES ESPECÍFICAS DA WIKIDATA
        # ==========================================
        "faiss_path": "/mnt/data/indexes/wikidata-2019",          # AJUSTE ESTE CAMINHO
        "caminho_faiss_ivfdata": "caminhos/para/wikidata/wikidata_index.ivfdata", # AJUSTE ESTE CAMINHO
        "dict_path": "caminhos/para/wikidata/wikidata_entities.json",         # AJUSTE ESTE CAMINHO
        
        # Parâmetro crítico para busca no índice Inverted File (IVF)
        "nprobe": 64, 
        
        "usar_cache_de": None,
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            # Marcado como None explícito para evitar confusões, já que a filtragem final não será executada
            "filtragem": None, 
        },
    }


def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())


def _montar_candidatos(entidades, recursos, config):
    textos = [base.montar_texto_nome_descricao(entidade) for entidade in entidades]
    return base.buscar_por_textos(textos, recursos, config["top_k_faiss"])


def executar_pipeline(pergunta, recursos):
    return base.executar_com_faiss_apenas_primeira_etapa(
        pergunta,
        recursos,
        describe_myself(),
        base.PROMPT_EXTRACAO_COM_DESCRICAO,
        _montar_candidatos,
    )