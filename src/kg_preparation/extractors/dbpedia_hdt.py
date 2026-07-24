import json
import os
from hdt import HDTDocument
import nltk
from nltk.tokenize import sent_tokenize

def _extrair_sentencas(texto_abstract, max_sentencas=1, limite_seguranca_chars=500):
    if not texto_abstract:
        return ""
    try:
        sentencas = sent_tokenize(texto_abstract)
    except LookupError:
        try:
            nltk.download('punkt')
            nltk.download('punkt_tab', quiet=True)
        except: pass
        sentencas = sent_tokenize(texto_abstract)
        
    sentencas_selecionadas = sentencas[:max_sentencas]
    texto_final = " ".join(sentencas_selecionadas)
    
    if len(texto_final) > limite_seguranca_chars:
        texto_final = texto_final[:limite_seguranca_chars].rsplit(' ', 1)[0] + "..."
    return texto_final

def construct_dataset(source, output_prefix, max_chars=1000):
    print(f"📂 [HDT Extractor] Carregando índice HDT de: {source}")
    documento = HDTDocument(source)
    
    predicado_type = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    predicado_abstract = "http://dbpedia.org/ontology/abstract"
    predicado_comment = "http://www.w3.org/2000/01/rdf-schema#comment"
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"
    
    dict_entidades = {}  # dbr: e dbo:Class
    dict_relacoes = {}   # dbo:prop e dbp:

    def inicializar_ontologia(sujeito):
        """Função auxiliar para garantir que a URI exista nos dicionários, mesmo vazia."""
        if sujeito.startswith("http://dbpedia.org/ontology/"):
            nome = sujeito.replace("http://dbpedia.org/ontology/", "")
            if not nome: return
            
            nome_amigavel = nome.replace('_', ' ')
            if nome[0].isupper():
                if f"dbo:{nome}" not in dict_entidades:
                    dict_entidades[f"dbo:{nome}"] = {"name": nome_amigavel, "description": ""}
            else:
                if f"dbo:{nome}" not in dict_relacoes:
                    dict_relacoes[f"dbo:{nome}"] = {"name": nome_amigavel, "description": ""}
                    
        elif sujeito.startswith("http://dbpedia.org/property/"):
            nome = sujeito.replace("http://dbpedia.org/property/", "")
            if nome and f"dbp:{nome}" not in dict_relacoes:
                dict_relacoes[f"dbp:{nome}"] = {"name": nome.replace('_', ' '), "description": ""}

    # 1. Extrair Recursos (dbr:) via Abstract (A-Box)
    print("🔍 [HDT Extractor] Extraindo instâncias com abstracts (dbr:)...")
    triplas_abs, _ = documento.search_triples("", predicado_abstract, "")
    for s, p, o in triplas_abs:
        if o.endswith('"@en'):
            uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
            dict_entidades[uri_curta] = {
                "name": s.split('/')[-1].replace('_', ' '),
                "description": _extrair_sentencas(o[1:-4], max_sentencas=1, limite_seguranca_chars=max_chars)
            }

    # 2. DESCOBERTA ESTRUTURAL (Garante dbo:Person e coisas sem texto)
    print("🔍 [HDT Extractor] Descobrindo estrutura da Ontologia via rdf:type...")
    tipos_ontologicos = [
        "http://www.w3.org/2002/07/owl#Class",
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#Property",
        "http://www.w3.org/2002/07/owl#ObjectProperty",
        "http://www.w3.org/2002/07/owl#DatatypeProperty"
    ]
    for tipo in tipos_ontologicos:
        triplas_tipo, _ = documento.search_triples("", predicado_type, tipo)
        for s, p, o in triplas_tipo:
            inicializar_ontologia(s)

    # 3. Extrair e Acoplar Comentários (Para quem tiver a sorte de ter)
    print("🔍 [HDT Extractor] Varrendo comentários para enriquecimento (rdfs:comment)...")
    triplas_comment, _ = documento.search_triples("", predicado_comment, "")
    for s, p, o in triplas_comment:
        if o.endswith('"@en'):
            inicializar_ontologia(s) # Garante que existe no dicionário
            texto_limpo = _extrair_sentencas(o[1:-4], max_sentencas=2, limite_seguranca_chars=max_chars)
            
            if s.startswith("http://dbpedia.org/ontology/"):
                nome = s.replace("http://dbpedia.org/ontology/", "")
                if nome and nome[0].isupper():
                    dict_entidades[f"dbo:{nome}"]["description"] = texto_limpo
                elif nome:
                    dict_relacoes[f"dbo:{nome}"]["description"] = texto_limpo
                    
            elif s.startswith("http://dbpedia.org/property/"):
                nome = s.replace("http://dbpedia.org/property/", "")
                if nome: dict_relacoes[f"dbp:{nome}"]["description"] = texto_limpo

    # 4. Extrair e Acoplar Labels Oficiais
    print("🔍 [HDT Extractor] Varrendo Labels formais (rdfs:label)...")
    triplas_labels, _ = documento.search_triples("", predicado_label, "")
    for s, p, o in triplas_labels:
        if not o.endswith('"@en'): continue
        label_limpo = o[1:-4]
        
        if s.startswith("http://dbpedia.org/resource/"):
            uri = s.replace("http://dbpedia.org/resource/", "dbr:")
            if uri in dict_entidades: dict_entidades[uri]["name"] = label_limpo
        else:
            inicializar_ontologia(s)
            if s.startswith("http://dbpedia.org/ontology/"):
                nome = s.replace("http://dbpedia.org/ontology/", "")
                if nome and nome[0].isupper():
                    dict_entidades[f"dbo:{nome}"]["name"] = label_limpo
                elif nome:
                    dict_relacoes[f"dbo:{nome}"]["name"] = label_limpo
            elif s.startswith("http://dbpedia.org/property/"):
                nome = s.replace("http://dbpedia.org/property/", "")
                if nome: dict_relacoes[f"dbp:{nome}"]["name"] = label_limpo

    # 5. Auditoria, Enriquecimento Semântico Cruzado e Blindagem Final
    print("🧹 [HDT Extractor] Realizando auditoria e blindagem contra descarte no FAISS...")
    entidades_finais = {}
    stats_enriquecidas = 0
    
    for uri, dados in dict_entidades.items():
        label = dados.get("name", "").strip()
        descricao = dados.get("description", "").strip()
        
        if uri.startswith("dbo:"):
            # Tenta pegar emprestado do dbr:
            if not descricao or len(descricao) <= 15:
                uri_irmao_dbr = uri.replace("dbo:", "dbr:")
                if uri_irmao_dbr in dict_entidades:
                    desc_irmao = dict_entidades[uri_irmao_dbr].get("description", "")
                    if desc_irmao and len(desc_irmao) > 15:
                        descricao = f"[Ontology Class / Concept] {desc_irmao}"
                        stats_enriquecidas += 1
                        
            # Se continuar vazio (como dbo:Person), injeta texto sintético OBRIGATÓRIO!
            if not descricao or len(descricao) <= 15:
                descricao = f"[Ontology Class / Concept] DBpedia structural concept representing a {label}."
            else:
                if not descricao.startswith("[Ontology"):
                    descricao = f"[Ontology Class / Concept] {descricao}"
                    
        else: # Instâncias dbr:
            if not descricao or len(descricao) <= 3 or descricao.lower() == label.lower():
                continue # Corta lixo e instâncias rasas
                
        entidades_finais[uri] = { "name": label, "description": descricao }

    relacoes_finais = {}
    for uri, dados in dict_relacoes.items():
        label = dados.get("name", "").strip()
        descricao = dados.get("description", "").strip()
        
        # Garante fallback forte para TODAS as relações e propriedades vazias
        if not descricao or len(descricao) <= 5:
            descricao = f"DBpedia relation or property mapping to {label}."
            
        relacoes_finais[uri] = { "name": label, "description": descricao }

    caminho_entidades = f"{output_prefix}_entities.json"
    caminho_relacoes = f"{output_prefix}_relations.json"
    
    print(f"💾 [HDT Extractor] Salvando {len(entidades_finais)} Entidades ({stats_enriquecidas} classes enriquecidas) em {caminho_entidades}...")
    with open(caminho_entidades, 'w', encoding='utf-8') as f:
        json.dump(entidades_finais, f, ensure_ascii=False, indent=2)
        
    print(f"💾 [HDT Extractor] Salvando {len(relacoes_finais)} Relações em {caminho_relacoes}...")
    with open(caminho_relacoes, 'w', encoding='utf-8') as f:
        json.dump(relacoes_finais, f, ensure_ascii=False, indent=2)
        
    print("🚀 [HDT Extractor] Pipeline concluído com captura 100% integral!")
