import os
os.environ["OMP_NUM_THREADS"] = "8"
os.environ["MKL_NUM_THREADS"] = "8"
os.environ["KMP_DUPLICATE_LIB_OK"] = "True"

import json
import faiss
import torch
from sentence_transformers import SentenceTransformer

BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5"

def auto_cura_faiss(caminho_faiss, caminho_mapping, caminho_json_entidades, usar_descricao):
    print(f"\n🩺 INICIANDO AUTO-CURA NO ÍNDICE: {caminho_faiss}")
    
    # 1. Carrega o mapping atual
    with open(caminho_mapping, 'r', encoding='utf-8') as f:
        mapping = json.load(f)
    
    # 2. Carrega o FAISS atual
    index = faiss.read_index(caminho_faiss)
    
    len_map = len(mapping)
    len_faiss = index.ntotal
    
    print(f"   -> Tamanho do Mapping: {len_map} entidades")
    print(f"   -> Tamanho do FAISS: {len_faiss} vetores")
    
    # 3. Sincronização Forçada (Corta o excesso do FAISS)
    if len_faiss > len_map:
        excesso = len_faiss - len_map
        print(f"   ⚠️ FAISS possui {excesso} vetores lixo/duplicados no final.")
        print("   ✂️ Amputando o final do FAISS para alinhar com o mapping...")
        seletor = faiss.IDSelectorRange(len_map, len_faiss)
        index.remove_ids(seletor)
        print(f"   -> Novo tamanho do FAISS: {index.ntotal} (Sincronizado!)")
    elif len_faiss < len_map:
        print("   ❌ ERRO FATAL: O FAISS é menor que o mapping. O índice está corrompido além da auto-cura.")
        return

    # 4. Lê a Fonte da Verdade (O Dicionário JSON)
    print("🔍 Comparando com a Fonte da Verdade (JSON)...")
    with open(caminho_json_entidades, 'r', encoding='utf-8') as f:
        dicionario = json.load(f)
        
    set_mapping = set(mapping)
    uris_faltantes = []
    textos_faltantes = []
    
    for uri, dados in dicionario.items():
        if uri not in set_mapping:
            nome = dados.get('name', '').strip()
            if usar_descricao:
                desc = dados.get('description', '').strip()
                texto = f"{nome} {desc}".strip() if desc else nome
            else:
                texto = nome
                
            if not texto: 
                texto = "empty entity"
                
            uris_faltantes.append(uri)
            textos_faltantes.append(texto)
            
    if not uris_faltantes:
        print("✅ O índice e o mapping já possuem todas as entidades do JSON!")
        # Salva o FAISS se tivemos que amputar algo no passo 3
        if len_faiss > len_map:
            faiss.write_index(index, caminho_faiss)
            print("   💾 FAISS re-salvo sem os vetores lixo.")
        return
        
    print(f"🚨 Encontradas {len(uris_faltantes)} entidades no JSON que faltam no banco.")
    print("🧠 Gerando embeddings limpos para elas...")
    
    # 5. Gera os embeddings de quem falta
    device = "cuda" if torch.cuda.is_available() else "cpu"
    modelo = SentenceTransformer(BGE_MODEL_NAME, device=device)
    novos_embeddings = modelo.encode(textos_faltantes, batch_size=256, show_progress_bar=True, normalize_embeddings=True)
    
    # 6. Injeta tudo certinho
    print("➕ Injetando e salvando...")
    index.add(novos_embeddings)
    faiss.write_index(index, caminho_faiss)
    
    mapping.extend(uris_faltantes)
    with open(caminho_mapping, 'w', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False)
        
    print(f"🎉 AUTO-CURA CONCLUÍDA! O banco agora tem {index.ntotal} entidades alinhadas com perfeição.")

# ==============================================================
# EXECUÇÃO:
# ==============================================================
if __name__ == "__main__":
    # COLOQUE AQUI O CAMINHO DO SEU ARQUIVO JSON COMPLETO (A sua fonte de verdade)
    JSON_ENTIDADES_COMPLETO = "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities.json"
    
    # Cura o Índice de Nomes
    auto_cura_faiss(
        caminho_faiss="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_faiss.faiss", 
        caminho_mapping="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_mapping.json", 
        caminho_json_entidades=JSON_ENTIDADES_COMPLETO,
        usar_descricao=True
    )
    
    # Cura o Índice Completo
    auto_cura_faiss(
        caminho_faiss="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_index_nomes.faiss", 
        caminho_mapping="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_mapping.json", 
        caminho_json_entidades=JSON_ENTIDADES_COMPLETO,
        usar_descricao=False
    )