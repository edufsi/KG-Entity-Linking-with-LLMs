from hdt import HDTDocument
import json

def obter_contextos_e_canonicizar(uris_candidatas, documento_hdt, max_chars=250):
    """
    Resolve redirecionamentos, remove duplicatas canônicas e busca os resumos.
    Transforma 25 candidatos ruidosos em ~5 a 10 candidatos puros!
    """
    predicado_abstract = "http://dbpedia.org/ontology/abstract"
    predicado_redirect = "http://dbpedia.org/ontology/wikiPageRedirects"
    
    candidatos_limpos = {}
    
    for uri in uris_candidatas:
        uri_completa = uri.replace("dbr:", "http://dbpedia.org/resource/")
        sujeito_busca = uri_completa
        
        # 1. VERIFICA REDIRECIONAMENTOS (Pula para o nó principal)
        triplas_redir, _ = documento_hdt.search_triples(uri_completa, predicado_redirect, "")
        for s, p, o in triplas_redir:
            sujeito_busca = o  # Atualiza o sujeito para a página oficial
            break 
            
        # A URI canônica final (oficial)
        uri_canonica = sujeito_busca.replace("http://dbpedia.org/resource/", "dbr:")
        
        # 2. DEDUPLICAÇÃO MÁGICA:
        # Se o FAISS achou 'dbr:Google_Videos' e 'dbr:Google_video', ambos
        # vão cair na mesma uri_canonica. Se já estiver no dicionário, pulamos!
        if uri_canonica in candidatos_limpos:
            continue
            
        # 3. BUSCA O RESUMO (ABSTRACT)
        triplas_abs, _ = documento_hdt.search_triples(sujeito_busca, predicado_abstract, "")
        
        texto_abstract = None
        for s, p, o in triplas_abs:
            if o.endswith('"@en'):
                texto_abstract = o[1:-4]
                break
                
        # 4. GUARDA O CONTEXTO
        if texto_abstract:
            resumo_curto = texto_abstract[:max_chars].rsplit(' ', 1)[0] + "..."
            candidatos_limpos[uri_canonica] = resumo_curto
        else:
            candidatos_limpos[uri_canonica] = "No description available."
            
    return candidatos_limpos

# --- TESTE ISOLADO PARA VOCÊ RODAR ---
if __name__ == "__main__":
    print("📂 Carregando HDT...")
    hdt_doc = HDTDocument("dbpedia2016-10/dbpedia2016-10.hdt") 
    
    # Simulando o lixo que o FAISS costuma devolver
    lixo_do_faiss = [
        "dbr:Barack_obama",         # Redirect
        "dbr:Barack_Obama",         # Oficial
        "dbr:President_Obama",      # Redirect
        "dbr:Google_Videos",        # Redirect
        "dbr:Google_Video",         # Oficial
        "dbr:Sam_Loyd"              # Oficial
    ]
    
    print(f"🔍 Candidatos antes da limpeza: {len(lixo_do_faiss)}")
    resultados = obter_contextos_e_canonicizar(lixo_do_faiss, hdt_doc)
    
    print(f"✨ Candidatos DEPOIS da limpeza: {len(resultados)}")
    print(json.dumps(resultados, indent=4, ensure_ascii=False))