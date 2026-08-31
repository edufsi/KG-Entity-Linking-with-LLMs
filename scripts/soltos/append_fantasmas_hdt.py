import json
import os
import faiss
import numpy as np
import gc  # Coletor de lixo da memória
from hdt import HDTDocument
from sentence_transformers import SentenceTransformer

# ---------------- CONFIGURAÇÕES ----------------
PREFIXO_INDICES = "data/indexes/2016-10/dbpedia_2016_10_hdt"
CAMINHO_HDT = "/mnt/d/dbpedia2016-10.hdt"

try:
    from config_2016_10 import BGE_MODEL_NAME
except ImportError:
    BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5"
# -----------------------------------------------

def carregar_modelo():
    print(f"🔄 A carregar o modelo de IA ({BGE_MODEL_NAME})...")
    return SentenceTransformer(BGE_MODEL_NAME)

def extrair_categorias_do_hdt(caminho_hdt):
    print(f"🔍 A abrir o HDT ({caminho_hdt}) para pescar Categorias perdidas...")
    documento = HDTDocument(caminho_hdt)
    predicado_label = "http://www.w3.org/2000/01/rdf-schema#label"
    
    novas_categorias = {}
    triplas, _ = documento.search_triples("", predicado_label, "")
    
    for s, p, o in triplas:
        if s.startswith("http://dbpedia.org/resource/Category:") and o.endswith('"@en'):
            uri_curta = s.replace("http://dbpedia.org/resource/", "dbr:")
            label = o[1:-4]
            desc = f"DBpedia structural classification category for topics related to {label}."
            novas_categorias[uri_curta] = {"name": label, "description": desc}
            
    print(f"✅ Pescadas {len(novas_categorias)} categorias do HDT!")
    return novas_categorias

def obter_vocabulario_externo():
    print("🔍 A preparar as 9 propriedades do Vocabulário Externo (W3C/FOAF/DC)...")
    vocabulario = {
        "http://xmlns.com/foaf/0.1/name": "name",
        "http://xmlns.com/foaf/0.1/nick": "nickname",
        "http://xmlns.com/foaf/0.1/homepage": "homepage website",
        "http://xmlns.com/foaf/0.1/surname": "surname last name",
        "http://xmlns.com/foaf/0.1/givenName": "given name first name",
        "http://purl.org/dc/terms/subject": "subject category topic",
        "http://www.w3.org/2004/02/skos/core#broader": "broader concept hypernym",
        "http://www.w3.org/2000/01/rdf-schema#label": "label name",
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#type": "type class concept"
    }
    
    novas_relacoes = {}
    for uri, nome in vocabulario.items():
        novas_relacoes[uri] = {
            "name": nome, 
            "description": f"Standard external ontology property representing {nome}."
        }
    return novas_relacoes

def injetar_nos_indices(prefixo_nome, novos_dados_dict, modelo):
    caminho_json = f"{PREFIXO_INDICES}_{prefixo_nome}.json"
    caminho_faiss = f"{PREFIXO_INDICES}_{prefixo_nome}_index.faiss"
    caminho_map = f"{PREFIXO_INDICES}_{prefixo_nome}_mapping.json"
    
    print(f"\n=======================================================")
    print(f"🛠️ INICIANDO CIRURGIA DE APPEND: {prefixo_nome.upper()}")
    print(f"=======================================================")
    
    with open(caminho_json, 'r', encoding='utf-8') as f:
        dados_originais = json.load(f)
        
    with open(caminho_map, 'r', encoding='utf-8') as f:
        mapeamento_atual = json.load(f)

    if isinstance(mapeamento_atual, list):
        uris_ja_indexadas = set(mapeamento_atual)
        formato_lista = True
    else:
        uris_ja_indexadas = set(mapeamento_atual.values())
        formato_lista = False

    uris_faltantes = []
    for uri, dados in novos_dados_dict.items():
        if uri not in uris_ja_indexadas:
            uris_faltantes.append(uri)
        dados_originais[uri] = dados

    if not uris_faltantes:
        print(f"✅ O índice {prefixo_nome} já tem tudo! A saltar...")
        return

    # Extraímos os textos AGORA, antes de deletar o JSON gigante da RAM
    print(f"⚠️ Preparando textos para {len(uris_faltantes)} itens em falta...")
    textos_faltantes = [f"{dados_originais[uri]['name']}: {dados_originais[uri]['description']}" for uri in uris_faltantes]

    # Atualiza o Mapping
    print("📝 A atualizar e salvar o mapeamento...")
    if formato_lista:
        mapeamento_atual.extend(uris_faltantes)
    else:
        maior_id = max([int(k) for k in mapeamento_atual.keys()]) if mapeamento_atual else -1
        for uri in uris_faltantes:
            maior_id += 1
            mapeamento_atual[str(maior_id)] = uri

    with open(caminho_map, 'w', encoding='utf-8') as f:
        json.dump(mapeamento_atual, f, ensure_ascii=False, indent=2)

    # Salva o JSON Principal
    print(f"💾 A guardar o JSON final em {caminho_json}...")
    with open(caminho_json, 'w', encoding='utf-8') as f:
        json.dump(dados_originais, f, ensure_ascii=False, indent=2)

    # ================= LIMPEZA DE MEMÓRIA (CRÍTICO) =================
    print("🧹 Esvaziando a memória RAM antes de carregar o FAISS...")
    del dados_originais
    del mapeamento_atual
    novos_dados_dict.clear()
    gc.collect()  # Força o Python a liberar a RAM para o S.O.
    # ================================================================

    print(f"⚙️ A carregar o gigantesco FAISS ({caminho_faiss}) para a RAM...")
    index = faiss.read_index(caminho_faiss)

    print(f"🧠 A gerar embeddings e injetar em lotes de 100.000 para não explodir a RAM...")
    tamanho_lote = 100000
    
    for i in range(0, len(textos_faltantes), tamanho_lote):
        fim = min(i + tamanho_lote, len(textos_faltantes))
        lote_textos = textos_faltantes[i:fim]
        
        print(f"   -> Processando lote {i} até {fim}...")
        lote_embeddings = modelo.encode(lote_textos, batch_size=256, show_progress_bar=True, normalize_embeddings=True)
        lote_embeddings = np.array(lote_embeddings).astype('float32')
        
        index.add(lote_embeddings)
        
        # Limpa o lote da memória
        del lote_textos
        del lote_embeddings
        gc.collect()

    print("💾 A salvar o índice FAISS final no disco...")
    faiss.write_index(index, caminho_faiss)

    print(f"🚀 Cirurgia no {prefixo_nome.upper()} concluída!")

if __name__ == "__main__":
    modelo_ia = carregar_modelo()
    
    relacoes_externas = obter_vocabulario_externo()
    injetar_nos_indices("relations", relacoes_externas, modelo_ia)
    
    categorias_hdt = extrair_categorias_do_hdt(CAMINHO_HDT)
    injetar_nos_indices("entities", categorias_hdt, modelo_ia)
    
    print("\n🎉 PIPELINE 100% BLINDADO! O próximo passo é rodar apenas a recriação do BM25.")