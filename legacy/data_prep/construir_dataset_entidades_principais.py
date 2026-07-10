from hdt import HDTDocument
import json



from nltk.tokenize import sent_tokenize


def extrair_sentencas(texto_abstract, max_sentencas=1, limite_seguranca_chars=500):
    """
    Extrai as N primeiras sentenças de forma inteligente.
    Possui um limite de segurança de caracteres caso as sentenças sejam anômalas.
    """
    if not texto_abstract:
        return ""
        
    # O NLTK separa as sentenças ignorando falsos pontos (como em U.S. ou Mr.)
    sentencas = sent_tokenize(texto_abstract)
    
    # Pega apenas as X primeiras sentenças
    sentencas_selecionadas = sentencas[:max_sentencas]
    texto_final = " ".join(sentencas_selecionadas)
    
    # Guardrail: Se a Wikipedia tiver uma sentença gigantesca, cortamos com segurança
    if len(texto_final) > limite_seguranca_chars:
        texto_final = texto_final[:limite_seguranca_chars].rsplit(' ', 1)[0] + "..."
        
    return texto_final


def construir_dataset_entidades_principais(caminho_hdt, caminho_saida_json, max_chars=1000):
    print("📂 Carregando índice HDT...")
    documento = HDTDocument(caminho_hdt)
    
    predicado_abstract = "http://dbpedia.org/ontology/abstract"
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"
    
    entidades_prontas = {}
    
    print("🔍 Extraindo abstracts (Isso filtra automaticamente os redirecionamentos!)...")
    # Busca todas as triplas de abstract
    triplas_abs, _ = documento.search_triples("", predicado_abstract, "")
    
    count = 0
    for s, p, o in triplas_abs:
        # Pega apenas os abstracts em inglês
        if o.endswith('"@en'):
            count += 1
            if count % 500000 == 0:
                print(f"Processados {count} abstracts...")
                
            uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
            
            # Limpa o texto do abstract
            texto_abstract = o[1:-4]
            # Corta de forma segura (não quebra a palavra ao meio)
            resumo_curto = extrair_sentencas(texto_abstract, max_sentencas=1, limite_seguranca_chars=max_chars)
            
            entidades_prontas[uri_curta] = {
                "abstract": resumo_curto
            }
            
    print(f"✅ Encontradas {len(entidades_prontas)} entidades principais. Buscando Labels...")
    
    # Agora buscamos os nomes (Labels) apenas para as entidades que já filtramos
    triplas_labels, _ = documento.search_triples("", predicado_label, "")
    for s, p, o in triplas_labels:
        if o.endswith('"@en'):
            uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
            
            if uri_curta in entidades_prontas:
                nome_limpo = o[1:-4]
                entidades_prontas[uri_curta]["label"] = nome_limpo
                
                # Monta a string final que irá para o Bi-Encoder!
                string_embedding = f"{nome_limpo}: {entidades_prontas[uri_curta]['abstract']}"
                entidades_prontas[uri_curta]["texto_embedding"] = string_embedding

    # Removemos as entidades que por acaso não tinham label em inglês
    entidades_finais = {k: v["texto_embedding"] for k, v in entidades_prontas.items() if "texto_embedding" in v}

    print(f"💾 Salvando {len(entidades_finais)} textos prontos para embedding...")
    with open(caminho_saida_json, 'w', encoding='utf-8') as f:
        json.dump(entidades_finais, f, ensure_ascii=False, indent=2)
        
    print("🚀 Concluído!")

# USO:
construir_dataset_entidades_principais("dbpedia2016-10/dbpedia2016-10.hdt", "entidades_para_biencoder.json")