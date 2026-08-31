import json
import os
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

# Carrega o modelo
try:
    from config_2016_10 import BGE_MODEL_NAME
except ImportError:
    BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5"

def gerar_embeddings_da_sua_ia(textos):
    print(f"🔄 A carregar o modelo de IA ({BGE_MODEL_NAME})...")
    modelo = SentenceTransformer(BGE_MODEL_NAME)
    
    print("🧠 A processar os textos e a transformar em vetores matemáticos...")
    embeddings = modelo.encode(
        textos, 
        batch_size=256,
        show_progress_bar=True, 
        normalize_embeddings=True
    )
    return embeddings

def fusao_e_append_ao_indice(caminho_json_original, caminho_json_novos, caminho_faiss, caminho_map):
    print(f"📂 A ler o JSON Original (dbo): {caminho_json_original}")
    with open(caminho_json_original, 'r', encoding='utf-8') as f:
        dados_originais = json.load(f)

    print(f"📂 A ler o JSON de Novas Propriedades (dbp): {caminho_json_novos}")
    with open(caminho_json_novos, 'r', encoding='utf-8') as f:
        dados_novos = json.load(f)

    print(f"📂 A ler o mapeamento antigo: {caminho_map}")
    with open(caminho_map, 'r', encoding='utf-8') as f:
        mapeamento_atual = json.load(f)

    # 1. Lida com o formato Lista do seu arquivo de mapping!
    if isinstance(mapeamento_atual, list):
        uris_ja_indexadas = set(mapeamento_atual)
        formato_lista = True
    else:
        uris_ja_indexadas = set(mapeamento_atual.values())
        formato_lista = False

    # 2. FUSÃO E DELTA: Descobrir quem falta e juntar tudo num JSON só
    uris_faltantes = []
    for uri, dados in dados_novos.items():
        if uri not in uris_ja_indexadas:
            uris_faltantes.append(uri)
        # Atualiza o dicionário original com as novas propriedades dbp:
        dados_originais[uri] = dados

    if not uris_faltantes:
        print("✅ Nenhuma URI nova detetada. O índice já está 100% atualizado!")
        return

    print(f"⚠️ Encontradas {len(uris_faltantes)} URIs em falta no índice. A iniciar IA...")

    # 3. Preparar os textos das URIs que faltaram
    textos_para_embeddar = []
    for uri in uris_faltantes:
        item = dados_originais[uri]
        texto_pronto = f"{item['name']}: {item['description']}"
        textos_para_embeddar.append(texto_pronto)

    # 4. Passar pela IA APENAS os textos que faltaram
    novos_embeddings = gerar_embeddings_da_sua_ia(textos_para_embeddar) 
    novos_embeddings = np.array(novos_embeddings).astype('float32')

    # 5. Acoplar ao FAISS existente
    print(f"⚙️ A carregar o FAISS original do disco ({caminho_faiss})...")
    index = faiss.read_index(caminho_faiss)
    
    if novos_embeddings.shape[1] != index.d:
        raise ValueError(f"❌ Erro: O novo vetor tem dimensão {novos_embeddings.shape[1]}, mas o FAISS espera {index.d}!")

    print(f"➕ A adicionar {len(uris_faltantes)} novos vetores ao FAISS...")
    index.add(novos_embeddings)
    faiss.write_index(index, caminho_faiss)

    # 6. Atualizar o Mapeamento JSON respeitando o formato Lista
    print("📝 A atualizar o dicionário de mapeamento...")
    if formato_lista:
        # Se for lista, basta adicionar ao final! O index da lista é o ID do FAISS.
        mapeamento_atual.extend(uris_faltantes)
    else:
        maior_id = max([int(k) for k in mapeamento_atual.keys()]) if mapeamento_atual else -1
        for uri in uris_faltantes:
            maior_id += 1
            mapeamento_atual[str(maior_id)] = uri

    with open(caminho_map, 'w', encoding='utf-8') as f:
        json.dump(mapeamento_atual, f, ensure_ascii=False, indent=2)

    # 7. A MÁGICA: Sobrescreve o arquivo JSON original com a versão Gordinha!
    print(f"💾 A guardar o JSON Base (agora com dbo e dbp fundidos) em {caminho_json_original}...")
    with open(caminho_json_original, 'w', encoding='utf-8') as f:
        json.dump(dados_originais, f, ensure_ascii=False, indent=2)

    print("🚀 [Fusão e Append Concluídos] Pipeline completamente sincronizado!")

# --- EXECUÇÃO ---
if __name__ == "__main__":
    # Ajuste o prefixo para o seu diretório real
    prefixo = "data/indexes/2016-04/dbpedia_2016_04_virtuoso"
    
    # O arquivo que extraímos com as definições dbp
    json_apenas_dbp = "data/indexes/2016-04/dbpedia_2016_04_virtuoso_relations_dbp.json"
    
    fusao_e_append_ao_indice(
        caminho_json_original=f"{prefixo}_relations.json",
        caminho_json_novos=json_apenas_dbp,
        caminho_faiss=f"{prefixo}_relations_index.faiss",
        caminho_map=f"{prefixo}_relations_mapping.json"
    )