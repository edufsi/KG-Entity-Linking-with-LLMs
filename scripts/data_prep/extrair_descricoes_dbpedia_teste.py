from hdt import HDTDocument
import json

def obter_contextos_hdt(uris_candidatas, documento_hdt, max_chars=250):
    """
    Recebe uma lista de URIs dbr: e busca os resumos no arquivo HDT.
    Resolve redirecionamentos automaticamente.
    """
    predicado_abstract = "http://dbpedia.org/ontology/abstract"
    predicado_redirect = "http://dbpedia.org/ontology/wikiPageRedirects"
    
    contextos = {}
    
    for uri in uris_candidatas:
        uri_completa = uri.replace("dbr:", "http://dbpedia.org/resource/")
        sujeito_busca = uri_completa
        
        # 1. VERIFICA REDIRECIONAMENTOS
        # Como o HDT é local, podemos fazer esse "salto" de forma instântanea
        triplas_redir, _ = documento_hdt.search_triples(uri_completa, predicado_redirect, "")
        for s, p, o in triplas_redir:
            sujeito_busca = o  # Atualiza o sujeito para a página real
            break # Pega o primeiro redirecionamento e sai
            
        # 2. BUSCA O RESUMO (ABSTRACT) DA PÁGINA REAL
        triplas_abs, _ = documento_hdt.search_triples(sujeito_busca, predicado_abstract, "")
        
        texto_abstract = None
        for s, p, o in triplas_abs:
            if o.endswith('"@en'):
                # Limpa as aspas iniciais e a tag de idioma final
                texto_abstract = o[1:-4]
                break
                
        # 3. GUARDA O CONTEXTO (Limitando o tamanho)
        if texto_abstract:
            # Cortamos o texto para não estourar a memória de contexto do Gemma 12B
            resumo_curto = texto_abstract[:max_chars].rsplit(' ', 1)[0] + "..."
            contextos[uri] = resumo_curto
        else:
            contextos[uri] = "No description available."
            
    return contextos

# --- TESTE ISOLADO PARA VOCÊ RODAR ---
if __name__ == "__main__":
    print("📂 Carregando HDT...")
    # ATENÇÃO: Use o caminho correto do seu arquivo HDT aqui!
    hdt_doc = HDTDocument("dbpedia2016-10/dbpedia2016-10.hdt") 
    
    teste_uris = ["dbr:Barack_Obama", "dbr:Google_Videos", "dbr:Sam_Loyd"]
    
    print("🔍 Buscando contextos...")
    resultados = obter_contextos_hdt(teste_uris, hdt_doc)
    
    print(json.dumps(resultados, indent=4, ensure_ascii=False))