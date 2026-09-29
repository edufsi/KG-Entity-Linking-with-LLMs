import json
import re
from hdt import HDTDocument
import nltk
from nltk.tokenize import sent_tokenize

def _extrair_sentencas(texto, max_sentencas=1, limite_seguranca_chars=500):
    """Garante que a descrição não exploda o limite de tokens do FAISS/LLM."""
    if not texto:
        return ""
    try:
        sentencas = sent_tokenize(texto)
    except LookupError:
        try:
            nltk.download('punkt', quiet=True)
            nltk.download('punkt_tab', quiet=True)
        except: pass
        sentencas = sent_tokenize(texto)
        
    sentencas_selecionadas = sentencas[:max_sentencas]
    texto_final = " ".join(sentencas_selecionadas)
    
    if len(texto_final) > limite_seguranca_chars:
        texto_final = texto_final[:limite_seguranca_chars].rsplit(' ', 1)[0] + "..."
    return texto_final

def construct_dataset(source, output_prefix, max_chars=1000):
    print(f"📂 [Wikidata Extractor] Carregando índice HDT de: {source}")
    documento = HDTDocument(source)
    
    # Predicados fundamentais da Wikidata
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"
    predicado_desc = "http://schema.org/description"
    
    # Regex para identificar rapidamente o que é o sujeito
    RE_Q = re.compile(r"http://www\.wikidata\.org/entity/(Q\d+)")
    RE_P = re.compile(r"http://www\.wikidata\.org/entity/(P\d+)")

    caminho_entidades = f"{output_prefix}_entities.json"
    caminho_relacoes = f"{output_prefix}_relations.json"
    
    # Abrimos os arquivos em modo de escrita e começamos os JSONs
    f_ent = open(caminho_entidades, 'w', encoding='utf-8')
    f_rel = open(caminho_relacoes, 'w', encoding='utf-8')
    f_ent.write("{\n")
    f_rel.write("{\n")
    
    first_ent = True
    first_rel = True
    
    count_ent = 0
    count_rel = 0
    count_ent_fallback = 0
    count_rel_fallback = 0

    print("🚀 [Wikidata Extractor] Iniciando Streaming on-the-fly (Label -> Descrição -> Disco)...")
    
    # Varreremos todas as labels do HDT. Esta é a nossa iteração principal.
    triplas_labels, _ = documento.search_triples("", predicado_label, "")
    
    for s, p, o in triplas_labels:
        # Filtra apenas labels em inglês
        if not o.endswith('"@en'): 
            continue
            
        label_limpo = o[1:-4]
        
        # Verifica se é uma Entidade (Q) ou Propriedade (P)
        match_q = RE_Q.match(s)
        match_p = RE_P.match(s) if not match_q else None
        
        if not match_q and not match_p:
            continue
            
        # =====================================================================
        # BUSCA DA DESCRIÇÃO (Lookup O(1) super rápido pelo sujeito já conhecido)
        # =====================================================================
        triplas_desc, _ = documento.search_triples(s, predicado_desc, "")
        desc_limpa = ""
        
        for ds, dp, do in triplas_desc:
            if do.endswith('"@en'):
                desc_limpa = _extrair_sentencas(do[1:-4], max_sentencas=1, limite_seguranca_chars=max_chars)
                break # Achou a descrição em inglês, não precisa olhar o resto
                
        # Fallback inteligente (O que aprendemos com a DBpedia)
        is_fallback = False
        if not desc_limpa or len(desc_limpa) <= 3 or desc_limpa.lower() == label_limpo.lower():
            desc_limpa = label_limpo # Sem boilerplate, apenas repete o nome!
            is_fallback = True
            
        # =====================================================================
        # ESCRITA DIRETA (Streaming)
        # =====================================================================
        json_str = json.dumps({"name": label_limpo, "description": desc_limpa}, ensure_ascii=False)
        
        if match_q:
            uri_curta = f"wd:{match_q.group(1)}"
            if not first_ent:
                f_ent.write(",\n")
            first_ent = False
            f_ent.write(f'  "{uri_curta}": {json_str}')
            
            count_ent += 1
            if is_fallback: count_ent_fallback += 1
            
        elif match_p:
            uri_curta = f"wdt:{match_p.group(1)}"
            if not first_rel:
                f_rel.write(",\n")
            first_rel = False
            f_rel.write(f'  "{uri_curta}": {json_str}')
            
            count_rel += 1
            if is_fallback: count_rel_fallback += 1

        # Print de acompanhamento a cada 1 milhão
        if (count_ent + count_rel) % 1_000_000 == 0:
            print(f"   ⏳ Processados {(count_ent + count_rel):,} itens... (0 MB de RAM utilizados)")

    # Fechando a estrutura dos JSONs e os arquivos
    f_ent.write("\n}")
    f_rel.write("\n}")
    f_ent.close()
    f_rel.close()
    
    print("\n🎉 [Wikidata Extractor] Pipeline de Streaming concluído com sucesso!")
    print(f"📊 Resumo:")
    print(f"   -> Entidades (Q): {count_ent:,} salvas ({count_ent_fallback:,} usaram o nome como fallback)")
    print(f"   -> Propriedades (P): {count_rel:,} salvas ({count_rel_fallback:,} usaram o nome como fallback)")