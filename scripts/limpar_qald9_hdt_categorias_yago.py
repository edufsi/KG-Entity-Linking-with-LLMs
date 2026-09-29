import json
import faiss
import numpy as np
import re
import os
from sentence_transformers import SentenceTransformer

# ==============================================================
# 1. LÓGICA DE LIMPEZA (BOILERPLATE REMOVAL)
# ==============================================================
def normalizar_uri(uri):
    """Garante que qualquer formato bizarro vire os prefixos curtos oficiais."""
    if not uri: return ""
    uri = str(uri).strip().strip("<>")
    
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("dbr:Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://dbpedia.org/class/yago/", "yago:")
    
    return uri.strip()

def limpar_entidade(uri_normalizada, dados_originais):
    """
    Limpa o boilerplate baseado no prefixo já normalizado.
    """
    # 1. YAGO
    if uri_normalizada.startswith("yago:"):
        nome = uri_normalizada.replace("yago:", "")
        # Remove Wikicat ou Category do começo (ignorando maiúsculas/minúsculas)
        nome = re.sub(r'^(Wikicat|Category)', '', nome, flags=re.IGNORECASE)
        # Quebra o CamelCase
        texto_separado = re.sub(r'(?<!^)(?=[A-Z])', ' ', nome)
        return texto_separado.replace('_', ' ').strip()
        
    # 2. CATEGORIAS
    elif uri_normalizada.startswith("dbc:"):
        nome = uri_normalizada.replace("dbc:", "")
        # Caso a palavra Category tenha vazado para o nome
        nome = re.sub(r'^(Category:)', '', nome, flags=re.IGNORECASE)
        return nome.replace('_', ' ').strip()
        
    # 3. DBO (Apenas o Boilerplate)
    elif uri_normalizada.startswith("dbo:"):
        desc = dados_originais.get("description", "")
        if "DBpedia structural concept representing a" in desc:
            nome = dados_originais.get("name", "").strip()
            if not nome:
                nome_bruto = uri_normalizada.replace("dbo:", "")
                nome = re.sub(r'(?<!^)(?=[A-Z])', ' ', nome_bruto).replace('_', ' ').strip()
            return nome
            
    return None

# ==============================================================
# 2. SCRIPT DE ATUALIZAÇÃO CIRÚRGICA
# ==============================================================
def atualizar_dataset_e_faiss(json_antigo_path, mapping_antigo_path, faiss_antigo_path, prefixo_saida):
    print("🔍 1. Carregando dados antigos...")
    with open(json_antigo_path, 'r', encoding='utf-8') as f:
        dados_antigos = json.load(f)
    
    with open(mapping_antigo_path, 'r', encoding='utf-8') as f:
        mapping_antigo = json.load(f)
        
    # Mapa rápido para achar o ID (linha do FAISS) a partir da URI
    mapa_uri_para_id = {uri: idx for idx, uri in enumerate(mapping_antigo)}

    dados_novos = {}
    uris_alteradas = set()

    print("🧹 2. Limpando YAGO, DBC e DBOs com boilerplate...")
    for uri, conteudo in dados_antigos.items():
        texto_limpo = limpar_entidade(normalizar_uri(uri), conteudo)
        
        if texto_limpo:
            # Substitui tanto o name quanto a description pelo texto puro do conceito
            dados_novos[uri] = {
                "name": texto_limpo,
                "description": texto_limpo
            }
            uris_alteradas.add(uri)
        else:
            # Mantém intacto (Recursos com abstract real, DBOs com descrições herdadas, etc.)
            dados_novos[uri] = conteudo

    print(f"✅ Limpeza concluída! {len(uris_alteradas)} entidades foram alteradas.")
    
    json_novo_path = f"{prefixo_saida}_entities.json"
    print(f"💾 Salvando novo JSON em: {json_novo_path}")
    with open(json_novo_path, 'w', encoding='utf-8') as f:
        json.dump(dados_novos, f, ensure_ascii=False, indent=2)

    # -----------------------------------------------------------
    # RECONSTRUÇÃO DO FAISS
    # -----------------------------------------------------------
    print("\n🧠 3. Iniciando reconstrução inteligente do FAISS...")
    print(f" -> Carregando FAISS Antigo: {faiss_antigo_path}")
    index_antigo = faiss.read_index(faiss_antigo_path)
    dimensao = index_antigo.d
    
    # Prepara o novo índice (Inner Product / Cosine Similarity)
    index_novo = faiss.IndexFlatIP(dimensao)
    
    print(" -> Carregando o Encoder (BAAI/bge-base-en-v1.5) apenas para as URIs alteradas...")
    encoder = SentenceTransformer("BAAI/bge-base-en-v1.5")
    
    mapping_novo = []
    vetores_lote = []
    
    # Barra de progresso rudimentar
    total = len(dados_novos)
    
    for i, (uri, conteudo) in enumerate(dados_novos.items()):
        mapping_novo.append(uri)
        
        if uri in uris_alteradas or uri not in mapa_uri_para_id:
            # 🛑 RECALCULA O EMBEDDING (Só para o que mudou)
            texto_para_encode = f"{conteudo['name']} {conteudo['description']}"
            vetor = encoder.encode(texto_para_encode, normalize_embeddings=True)
            vetores_lote.append(vetor)
        else:
            # 🟢 REAPROVEITA DO FAISS ANTIGO (Operação super rápida)
            id_antigo = mapa_uri_para_id[uri]
            vetor_antigo = index_antigo.reconstruct(id_antigo)
            vetores_lote.append(vetor_antigo)
            
        # Adiciona em lotes de 10.000 para não estourar a RAM
        if len(vetores_lote) == 10000:
            index_novo.add(np.array(vetores_lote).astype('float32'))
            vetores_lote = []
            print(f"    Processados {i+1}/{total}...")

    # Adiciona o restante
    if vetores_lote:
        index_novo.add(np.array(vetores_lote).astype('float32'))

    faiss_novo_path = f"{prefixo_saida}_entities_faiss.faiss"
    mapping_novo_path = f"{prefixo_saida}_entities_mapping.json"
    
    print(f"\n💾 Salvando novo FAISS em: {faiss_novo_path}")
    faiss.write_index(index_novo, faiss_novo_path)
    
    print(f"💾 Salvando novo MAPPING em: {mapping_novo_path}")
    with open(mapping_novo_path, 'w', encoding='utf-8') as f:
        json.dump(mapping_novo, f, ensure_ascii=False)
        
    print("\n🎉 Operação concluída! Os embeddings antigos foram aproveitados e os novos gerados.")

if __name__ == "__main__":
    # COLOQUE AQUI OS SEUS CAMINHOS REAIS:
    ATUAL = "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_hdt"
    NOVO = "/mnt/e/data/indexes/2016-10/dbpedia_2016_10_limpo"


    print("Teste")
    atualizar_dataset_e_faiss(
        json_antigo_path=f"{ATUAL}_entities.json",
        mapping_antigo_path=f"{ATUAL}_entities_mapping.json",
        faiss_antigo_path=f"{ATUAL}_entities_faiss.faiss", # O índice COMPLETO
        prefixo_saida=NOVO
    )