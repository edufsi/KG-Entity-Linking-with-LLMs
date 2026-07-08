import json
from hdt import HDTDocument
import nltk
from nltk.tokenize import sent_tokenize

def _extrair_sentencas(texto_abstract, max_sentencas=1, limite_seguranca_chars=500):
    """Função interna auxiliar para resumir textos."""
    if not texto_abstract:
        return ""
        
    try:
        sentencas = sent_tokenize(texto_abstract)
    except LookupError:
        nltk.download('punkt') # Baixa automaticamente se faltar na máquina
        sentencas = sent_tokenize(texto_abstract)
        
    sentencas_selecionadas = sentencas[:max_sentencas]
    texto_final = " ".join(sentencas_selecionadas)
    
    if len(texto_final) > limite_seguranca_chars:
        texto_final = texto_final[:limite_seguranca_chars].rsplit(' ', 1)[0] + "..."
        
    return texto_final

def construct_dataset(source, output_path, max_chars=1000):
    """
    Interface obrigatória do extrator.
    :param source: Caminho local para o arquivo .hdt
    :param output_path: Caminho para salvar o json de saída
    """
    print(f"📂 [HDT Extractor] Carregando índice HDT de: {source}")
    documento = HDTDocument(source)
    
    predicado_abstract = "http://dbpedia.org/ontology/abstract"
    predicado_comment = "http://www.w3.org/2000/01/rdf-schema#comment"
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"
    
    entidades_prontas = {}
    
    # 1. Extrair Recursos (dbr:) via Abstract
    print("🔍 [HDT Extractor] Extraindo abstracts de instâncias (dbr:)...")
    triplas_abs, _ = documento.search_triples("", predicado_abstract, "")
    for s, p, o in triplas_abs:
        if o.endswith('"@en'):
            uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
            texto_limpo = o[1:-4]
            entidades_prontas[uri_curta] = {
                "descricao": _extrair_sentencas(texto_limpo, max_sentencas=1, limite_seguranca_chars=max_chars)
            }
            
    # 2. Extrair Classes (dbo:) via Comment
    print("🔍 [HDT Extractor] Extraindo descrições de Classes (dbo:)...")
    triplas_comment, _ = documento.search_triples("", predicado_comment, "")
    for s, p, o in triplas_comment:
        if o.endswith('"@en') and s.startswith("http://dbpedia.org/ontology/"):
            nome_entidade = s.replace("http://dbpedia.org/ontology/", "")
            if nome_entidade and nome_entidade[0].isupper():
                uri_curta = f"dbo:{nome_entidade}"
                texto_limpo = o[1:-4]
                entidades_prontas[uri_curta] = {
                    "descricao": _extrair_sentencas(texto_limpo, max_sentencas=2, limite_seguranca_chars=max_chars)
                }
                
    # 3. Extrair Labels
    print("🔍 [HDT Extractor] Buscando Labels para todas as URIs encontradas...")
    triplas_labels, _ = documento.search_triples("", predicado_label, "")
    for s, p, o in triplas_labels:
        if o.endswith('"@en'):
            uri_curta = None
            if s.startswith("http://dbpedia.org/resource/"):
                uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
            elif s.startswith("http://dbpedia.org/ontology/"):
                nome = s.replace("http://dbpedia.org/ontology/", "")
                if nome and nome[0].isupper(): uri_curta = f"dbo:{nome}"
            
            if uri_curta and uri_curta in entidades_prontas:
                entidades_prontas[uri_curta]["label"] = o[1:-4]

    # 4. Auditoria e Limpeza (Conforme seu script original)
    print("🧹 [HDT Extractor] Realizando auditoria de qualidade...")
    entidades_finais = {}
    stats_validas = 0

    for uri, dados in entidades_prontas.items():
        if "label" not in dados: continue
            
        label = dados["label"].strip()
        descricao = dados["descricao"].strip()
        
        if not descricao or len(descricao) <= 3 or descricao.lower() == label.lower():
            continue
            
        entidades_finais[uri] = f"{label}: {descricao}"
        stats_validas += 1

    print(f"💾 [HDT Extractor] Salvando {stats_validas} entidades validadas em {output_path}...")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(entidades_finais, f, ensure_ascii=False, indent=2)
        
    print("🚀 [HDT Extractor] Concluído!")