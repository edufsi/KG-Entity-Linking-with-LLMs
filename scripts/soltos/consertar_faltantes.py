import json
import faiss

# Se você rodou o script de injeção mais de uma vez, 
# multiplique esse valor (ex: se rodou 2 vezes, coloque 66)
QTD_DUPLICADAS = 33

def limpar_duplicatas(caminho_faiss, caminho_mapping):
    print(f"\n🧹 INICIANDO LIMPEZA: {caminho_faiss}")
    
    # 1. Restaurar o arquivo de Mapping (JSON)
    with open(caminho_mapping, 'r', encoding='utf-8') as f:
        mapping = json.load(f)
        
    total_atual = len(mapping)
    print(f"   -> Total atual no mapping: {total_atual} entidades")
    
    # Corta fora os últimos 33 itens da lista
    mapping_limpo = mapping[:-QTD_DUPLICADAS]
    
    with open(caminho_mapping, 'w', encoding='utf-8') as f:
        json.dump(mapping_limpo, f, ensure_ascii=False)
    print(f"   -> Mapping restaurado para: {len(mapping_limpo)} entidades")

    # 2. Restaurar o Índice FAISS
    index = faiss.read_index(caminho_faiss)
    total_faiss = index.ntotal
    print(f"   -> Total atual no FAISS: {total_faiss} vetores")
    
    if total_faiss != total_atual:
        print("   ⚠️ AVISO: O FAISS e o Mapping estão dessincronizados!")
        
    # O FAISS usa um seletor de range para deletar IDs. 
    # Queremos deletar do ID (total - 33) até o ID (total)
    id_inicio = total_faiss - QTD_DUPLICADAS
    id_fim = total_faiss
    
    seletor = faiss.IDSelectorRange(id_inicio, id_fim)
    index.remove_ids(seletor)
    
    faiss.write_index(index, caminho_faiss)
    print(f"   -> FAISS restaurado para: {index.ntotal} vetores")
    print("✅ Operação concluída com sucesso!")

if __name__ == "__main__":
    # Limpa o Índice de Nomes
    limpar_duplicatas(
        caminho_faiss="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_faiss.faiss", 
        caminho_mapping="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_mapping.json"
    )
    
    # Limpa o Índice Completo
    limpar_duplicatas(
        caminho_faiss="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_index_nomes.faiss", 
        caminho_mapping="/mnt/e/data/indexes/2016-04/dbpedia_2016_04_virtuoso_entities_mapping.json"
    )