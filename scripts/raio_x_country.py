import json
import faiss
import torch
import numpy as np
from sentence_transformers import SentenceTransformer

# Substitua pelos caminhos reais
FAISS_NOMES = "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_index_nomes.faiss"
MAPPING_NOMES = "/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_mapping.json"

def investigar_country():
    print("🕵️ INICIANDO INVESTIGAÇÃO DO MISTÉRIO 'COUNTRY'\n")
    
    # 1. Encontrar o ID de dbo:Country
    with open(MAPPING_NOMES, 'r', encoding='utf-8') as f:
        mapping = json.load(f)
        
    alvo = "dbo:Country"
    if alvo not in mapping:
        print(f"❌ {alvo} NÃO ESTÁ NO MAPPING! Mistério resolvido.")
        return
        
    idx_alvo = mapping.index(alvo)
    print(f"✅ {alvo} encontrado no Índice: {idx_alvo}")
    
    # E vamos achar os "impostores" que ficaram na frente
    impostor1 = "dbr:Country_Is"
    impostor2 = "dbr:Countryfile"
    idx_imp1 = mapping.index(impostor1) if impostor1 in mapping else -1
    idx_imp2 = mapping.index(impostor2) if impostor2 in mapping else -1
    
    # 2. Carregar o FAISS de Nomes
    print("\n📦 Carregando FAISS de Nomes...")
    index_nomes = faiss.read_index(FAISS_NOMES)
    
    # O FAISS.reconstruct(id) puxa o vetor exato que tá salvo no banco!
    vetor_dbo_country = index_nomes.reconstruct(idx_alvo)
    
    vetor_imp1 = index_nomes.reconstruct(idx_imp1) if idx_imp1 != -1 else None
    vetor_imp2 = index_nomes.reconstruct(idx_imp2) if idx_imp2 != -1 else None
    
    # 3. Gerar o vetor de "country" ao vivo (O que a LLM enviou)
    print("\n🧠 Gerando vetor 'country' (minúsculo) ao vivo para comparar...")
    modelo = SentenceTransformer("BAAI/bge-base-en-v1.5")
    vetor_ao_vivo = modelo.encode(["country"], normalize_embeddings=True)[0]
    
    # 4. A Prova dos 9 (Calculando Cosseno manual)
    sim_verdadeiro = np.dot(vetor_ao_vivo, vetor_dbo_country)
    print(f"\n📊 RESULTADOS DA SIMILARIDADE COM A BUSCA 'country':")
    print(f"🎯 dbo:Country (O que deveria ganhar): {sim_verdadeiro:.5f}")
    
    if vetor_imp1 is not None:
        sim_imp1 = np.dot(vetor_ao_vivo, vetor_imp1)
        print(f"👻 dbr:Country_Is (O 1º Colocado):    {sim_imp1:.5f}")
    
    if vetor_imp2 is not None:
        sim_imp2 = np.dot(vetor_ao_vivo, vetor_imp2)
        print(f"👻 dbr:Countryfile (O 2º Colocado):  {sim_imp2:.5f}")
        
    print("\n🔍 CONCLUSÃO:")
    if sim_verdadeiro > 0.999:
        print("-> O vetor de dbo:Country é IDÊNTICO ao 'country' minúsculo.")
        print("-> O FAISS e o Mapping estão CORRETOS.")
        print("-> O erro provavelmente ocorreu no script de busca do seu experimento (talvez tenha enviado sujeira da descrição junto ao buscar no banco de Nomes).")
    else:
        print("-> O vetor de dbo:Country NÃO BATE com 'country' minúsculo.")
        print("-> O FAISS provavelmente salvou o vetor usando maiúsculas ou pegou lixo da string (O Fantasma do Case Sensitivity).")

if __name__ == "__main__":
    investigar_country()