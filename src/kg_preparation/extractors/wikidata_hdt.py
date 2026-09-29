import json
import os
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
    
    dict_entidades = {}  # wd:Q...
    dict_relacoes = {}   # wdt:P...

    # Regex para identificar rapidamente o que é o sujeito
    RE_Q = re.compile(r"http://www\.wikidata\.org/entity/(Q\d+)")
    RE_P = re.compile(r"http://www\.wikidata\.org/entity/(P\d+)")

    # 1. Extrair Labels (O que define a existência do item no nosso índice)
    print("🔍 [Wikidata Extractor] Varrendo Labels formais (rdfs:label) em Inglês...")
    triplas_labels, _ = documento.search_triples("", predicado_label, "")
    for s, p, o in triplas_labels:
        if not o.endswith('"@en'): 
            continue
            
        label_limpo = o[1:-4]
        
        # Identifica se é Entidade (Q) ou Propriedade (P)
        match_q = RE_Q.match(s)
        if match_q:
            uri_curta = f"wd:{match_q.group(1)}"
            dict_entidades[uri_curta] = {"name": label_limpo, "description": ""}
            continue
            
        match_p = RE_P.match(s)
        if match_p:
            # Salvamos como wdt: pois é o prefixo de uso direto nas queries SPARQL
            uri_curta = f"wdt:{match_p.group(1)}"
            dict_relacoes[uri_curta] = {"name": label_limpo, "description": ""}

    print(f"✅ Encontradas {len(dict_entidades)} entidades e {len(dict_relacoes)} relações com labels.")

    # 2. Extrair Descrições Oficiais (schema:description)
    print("🔍 [Wikidata Extractor] Acoplando descrições curtas (schema:description)...")
    triplas_desc, _ = documento.search_triples("", predicado_desc, "")
    for s, p, o in triplas_desc:
        if not o.endswith('"@en'): 
            continue
            
        desc_limpa = _extrair_sentencas(o[1:-4], max_sentencas=1, limite_seguranca_chars=max_chars)
        
        match_q = RE_Q.match(s)
        if match_q:
            uri_curta = f"wd:{match_q.group(1)}"
            if uri_curta in dict_entidades:
                dict_entidades[uri_curta]["description"] = desc_limpa
            continue
            
        match_p = RE_P.match(s)
        if match_p:
            uri_curta = f"wdt:{match_p.group(1)}"
            if uri_curta in dict_relacoes:
                dict_relacoes[uri_curta]["description"] = desc_limpa

# 3 & 4. Auditoria, Enriquecimento e Salvamento DIRETO NO DISCO (Streaming OOM-Safe)
    caminho_entidades = f"{output_prefix}_entities.json"
    caminho_relacoes = f"{output_prefix}_relations.json"
    
    print(f"🧹 e 💾 [Wikidata Extractor] Auditando e salvando Entidades (Iteração Destrutiva para poupar RAM)...")
    stats_entidades_enriquecidas = 0
    total_entidades = len(dict_entidades)
    
    # Abre o arquivo e escreve manualmente a estrutura do JSON
    with open(caminho_entidades, 'w', encoding='utf-8') as f:
        f.write("{\n")
        is_first = True
        
        # .popitem() pega um item e o remove do dicionário original, liberando RAM a cada loop!
        while dict_entidades:
            uri, dados = dict_entidades.popitem()
            label = dados.get("name", "").strip()
            descricao = dados.get("description", "").strip()
            
            # Fallback de contexto
            if not descricao or len(descricao) <= 3 or descricao.lower() == label.lower():
                descricao = f"[Wikidata Entity] Concept or instance representing {label}."
                stats_entidades_enriquecidas += 1
                
            # Formata apenas este item e escreve no disco
            json_str = json.dumps({"name": label, "description": descricao}, ensure_ascii=False)
            
            if not is_first:
                f.write(",\n")
            is_first = False
            
            f.write(f'  "{uri}": {json_str}')
            
        f.write("\n}")
        
    print(f"✅ Entidades salvas: {total_entidades} ({stats_entidades_enriquecidas} com fallback). Dicionário de entidades limpo da RAM!")

    print(f"🧹 e 💾 [Wikidata Extractor] Auditando e salvando Relações...")
    stats_relacoes_enriquecidas = 0
    total_relacoes = len(dict_relacoes)
    
    with open(caminho_relacoes, 'w', encoding='utf-8') as f:
        f.write("{\n")
        is_first = True
        
        while dict_relacoes:
            uri, dados = dict_relacoes.popitem()
            label = dados.get("name", "").strip()
            descricao = dados.get("description", "").strip()
            
            if not descricao or len(descricao) <= 3:
                descricao = f"[Wikidata Property] Structural relation mapping to {label}."
                stats_relacoes_enriquecidas += 1
                
            json_str = json.dumps({"name": label, "description": descricao}, ensure_ascii=False)
            
            if not is_first:
                f.write(",\n")
            is_first = False
            
            f.write(f'  "{uri}": {json_str}')
            
        f.write("\n}")

    print(f"✅ Relações salvas: {total_relacoes} ({stats_relacoes_enriquecidas} com fallback).")
    print("🚀 [Wikidata Extractor] Pipeline concluído com sucesso!")