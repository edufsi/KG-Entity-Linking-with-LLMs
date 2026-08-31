from src.methods import dbo_variants as base
from itertools import zip_longest

def describe_myself():
    return {
        "nome_pipeline": "DBO Híbrido: Nome (25) + Nome_Desc (25) - APENAS RECUPERACAO",
        "detalhes_metodologia": (
            "Avaliação focada em Recall. O LLM extrai conceitos com descricoes. "
            "A recuperacao faz duas buscas FAISS independentes (Nome vs Nome+Desc) e "
            "intercala os resultados para maximizar a cobertura semantica no Top K."
        ),
        "modelo_llm": "gemma3:12b",
        "top_k_faiss_nome": 50,
        "top_k_faiss_nome_descricao": 50,
        "usar_cache_de": None, # Obrigatório estar None para forçar a nova busca!
        "prompts_utilizados": {
            "extracao": base.PROMPT_EXTRACAO_COM_DESCRICAO,
            # Não tem prompt de filtragem, pois a etapa 3 será pulada
            "filtragem": None, 
        },
    }

def carregar_recursos():
    return base.carregar_recursos_padrao(describe_myself())

def _montar_candidatos(entidades, recursos, config):
    textos_nome = [base.montar_texto_nome(entidade) for entidade in entidades]
    textos_nome_descricao = [base.montar_texto_nome_descricao(entidade) for entidade in entidades]

    candidatos_nome = base.buscar_por_textos(
        textos_nome, recursos, config["top_k_faiss_nome"]
    )
    candidatos_nome_descricao = base.buscar_por_textos(
        textos_nome_descricao, recursos, config["top_k_faiss_nome_descricao"]
    )
    
    cand_fundidos = []
    
    # Itera sobre os resultados de cada entidade extraída
    for l1, l2 in zip(candidatos_nome, candidatos_nome_descricao):
        
        # O zip_longest garante que intercalamos perfeitamente até o fim, 
        # mesmo se uma busca retornar menos resultados que a outra
        intercalados = [
            val for pair in zip_longest(l1, l2) 
            for val in pair if val is not None
        ]
        
        # Remove duplicatas preservando a ordem (priorizando os primeiros hits)
        lista_desduplicada = list(dict.fromkeys(intercalados))
        cand_fundidos.append(lista_desduplicada)

    return cand_fundidos

def executar_pipeline(pergunta, recursos):
    config = describe_myself()
    
    # Chama explicitamente a versão que pula a etapa 3!
    return base.executar_com_faiss_apenas_primeira_etapa(
        pergunta,
        recursos,
        config,
        config["prompts_utilizados"]["extracao"],
        _montar_candidatos,
    )