from hdt import HDTDocument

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



def visualizar_textos_biencoder(caminho_hdt, uris_teste, max_chars=2000):
    print(f"📂 Carregando índice HDT (isso pode levar alguns segundos)...")
    try:
        documento = HDTDocument(caminho_hdt)
    except Exception as e:
        print(f"❌ Erro ao carregar o HDT: {e}")
        return

    predicado_abstract = "http://dbpedia.org/ontology/abstract"
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"

    print(f"🔍 Inspecionando {len(uris_teste)} entidades...\n")
    print("-" * 70)

    for uri in uris_teste:
        uri_completa = uri.replace("dbr:", "http://dbpedia.org/resource/")
        
        # 1. Busca o Abstract em inglês
        triplas_abs, _ = documento.search_triples(uri_completa, predicado_abstract, "")
        texto_abstract = None
        for s, p, o in triplas_abs:
            if o.endswith('"@en'):
                texto_abstract = o[1:-4]
                break
                
        # 2. Busca o Label (Nome oficial) em inglês
        triplas_label, _ = documento.search_triples(uri_completa, predicado_label, "")
        texto_label = None
        for s, p, o in triplas_label:
            if o.endswith('"@en'):
                texto_label = o[1:-4]
                break

        # 3. Formata e imprime o resultado
        print(f"🔹 URI Original: {uri}")
        
        if texto_abstract and texto_label:
            # Corta o abstract no último espaço antes do limite max_chars e adiciona um ponto
            resumo_curto = extrair_sentencas(texto_abstract, max_sentencas=2, limite_seguranca_chars=max_chars)

            
            # Esta é a string exata que o BGE / E5 vai transformar em vetor!
            string_final = f"{texto_label}: {resumo_curto}"
            
            print(f"🏷️  Label encontrado: '{texto_label}'")
            print(f"📝 Tamanho do Abstract Original: {len(texto_abstract)} caracteres")
            print(f"🧠 Texto para o Bi-Encoder ({len(string_final)} chars):")
            print(f"   \"{string_final}\"")
        else:
            print("❌ ERRO: Entidade não possui Label ou Abstract em inglês.")
            print("   (Provavelmente é um redirecionamento ou a URI está incorreta).")
            
        print("-" * 70)

# ==========================================
# ÁREA DE TESTE
# ==========================================
if __name__ == "__main__":
    # Coloque o caminho correto do seu arquivo HDT aqui
    CAMINHO_DO_HDT = "dbpedia2016-10/dbpedia2016-10.hdt"
    
    # Lista de URIs para testar. Misturei algumas famosas e conceitos.
    LISTA_TESTE = [
        "dbr:Barack_Obama", 
        "dbr:Google_Video", # Note que usei a página principal, não o redirect Google_Videos
        "dbr:Marine_Corps_Air_Station_Kaneohe_Bay",
        "dbr:Machine_learning",
        "dbr:Neil_Brown_(Australian_politician)"
    ]
    
    visualizar_textos_biencoder(CAMINHO_DO_HDT, LISTA_TESTE)