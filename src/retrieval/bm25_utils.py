import os
import re
import joblib
from rank_bm25 import BM25Okapi

def tokenizar_rapido(texto):
    """
    Tokenização ultrarrápida baseada em Regex.
    Remove pontuações severas e converte para minúsculo.
    É muito mais rápida que o nltk.word_tokenize para construir grandes índices BM25.
    """
    if not texto:
        return []
    # Mantém apenas caracteres alfanuméricos e descarta pontuação solta
    return re.findall(r'\b\w+\b', texto.lower())

def preparar_texto_entidade_bm25(nome, descricao, aliases=None):
    """
    TRUQUE DE ENGENHARIA: Repetimos o nome da entidade 3 vezes para dar mais
    peso sintático ao rótulo exato (exact match) em relação às palavras da descrição.
    """
    partes = [nome, nome, nome] # Peso 3x para o rótulo principal
    
    if aliases:
        if isinstance(aliases, list):
            partes.extend(aliases)
        else:
            partes.append(str(aliases))
            
    if descricao:
        partes.append(descricao)
        
    return " ".join(partes)

def construir_e_salvar_bm25(dict_entidades, caminho_saida_bm25):
    """
    Constrói o índice BM25 a partir do dicionário/JSON de entidades e salva no disco.
    
    dict_entidades deve ser no formato:
    { "http://...": {"name": "...", "description": "..."}, ... }
    OU uma lista de dicionários com chaves "uri"/"name"/"description".
    """
    print(f"Iniciando tokenizacao para o BM25 ({len(dict_entidades)} entidades)...")
    
    uris_ordenadas = []
    textos_corpus = []
    
    # Suporta tanto formato dicionário quanto lista
    itens = dict_entidades.items() if isinstance(dict_entidades, dict) else [
        (item.get("uri", item.get("id")), item) for item in dict_entidades
    ]
    
    for uri, dados in itens:
        if isinstance(dados, str):
            nome = uri.split(":", 1)[-1].replace("_", " ")
            desc = dados
            aliases = []
        else:
            nome = dados.get("name", dados.get("label", ""))
            desc = dados.get("description", dados.get("descricao", dados.get("comment", "")))
            aliases = dados.get("aliases", [])
        
        texto_otimizado = preparar_texto_entidade_bm25(nome, desc, aliases)
        tokens = tokenizar_rapido(texto_otimizado)
        
        # Só indexamos entidades que possuem algum texto válido
        if tokens:
            uris_ordenadas.append(uri)
            textos_corpus.append(tokens)
            
    print("Construindo estrutura matematica BM25Okapi...")
    bm25_index = BM25Okapi(textos_corpus)
    
    # Empacotamos o índice E a ordem exata das URIs em um único pacote
    pacote_bm25 = {
        "bm25_index": bm25_index,
        "uris_ordenadas": uris_ordenadas
    }
    
    # Salva no disco usando compressão leve (rápido para ler/escrever)
    print(f"Salvando indice BM25 em: {caminho_saida_bm25}")
    pasta_saida = os.path.dirname(caminho_saida_bm25)
    if pasta_saida:
        os.makedirs(pasta_saida, exist_ok=True)
    joblib.dump(pacote_bm25, caminho_saida_bm25, compress=3)
    print("Indice BM25 salvo com sucesso!")
    
    return pacote_bm25

def carregar_indice_bm25(caminho_arquivo_bm25):
    """
    Carrega o índice BM25 do disco em milissegundos.
    """
    if not os.path.exists(caminho_arquivo_bm25):
        raise FileNotFoundError(f"Indice BM25 nao encontrado em: {caminho_arquivo_bm25}")
        
    print(f"Carregando indice BM25 de: {caminho_arquivo_bm25}...")
    pacote = joblib.load(caminho_arquivo_bm25)
    return pacote["bm25_index"], pacote["uris_ordenadas"]

def buscar_bm25(query, bm25_index, uris_ordenadas, top_k=10):
    """
    Executa a busca lexical sintática e retorna as URIs mais relevantes.
    """
    tokens_query = tokenizar_rapido(query)
    if not tokens_query:
        return []
        
    # get_scores calcula a relevância BM25 da query contra todo o corpus
    doc_scores = bm25_index.get_scores(tokens_query)
    
    # Pegamos os índices dos maiores scores no array NumPy
    top_indices = doc_scores.argsort()[::-1][:top_k]
    
    # Filtramos para retornar apenas se o score for maior que zero
    uris_recuperadas = [
        uris_ordenadas[i] for i in top_indices if doc_scores[i] > 0
    ]
    
    return uris_recuperadas
