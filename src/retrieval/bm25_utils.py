import os
import json
from pyserini.search.lucene import LuceneSearcher

def carregar_indice_bm25(caminho_indice_lucene):
    """
    Conecta ao índice Lucene salvo no disco via Pyserini.
    A inicialização é quase instantânea e não consome RAM.
    """
    if not os.path.exists(caminho_indice_lucene):
        raise FileNotFoundError(f"Índice Lucene não encontrado em: {caminho_indice_lucene}")
        
    print(f"⚡ Conectando ao índice Lucene em: {caminho_indice_lucene}...")
    
    searcher = LuceneSearcher(caminho_indice_lucene)
    
    # Configura o analisador léxico interno para inglês (otimiza stopwords e stemming)
    searcher.set_language('en') 
    
    return searcher

def buscar_bm25(query, searcher, top_k=10):
    """
    Executa a busca lexical ultra-rápida direto no disco.
    """
    if not query or not searcher:
        return []

    candidatos_uris = []
    try:
        # A mágica do Lucene acontece aqui (retorna objetos 'hits' já ordenados por score)
        hits = searcher.search(query, k=top_k)
        
        # Extraímos as URIs (docid) dos hits
        for hit in hits:
            candidatos_uris.append(hit.docid)
            
    except Exception as e:
        print(f"⚠️ Erro na busca BM25 Pyserini: {e}")
        
    return candidatos_uris

# =====================================================================
# FUNÇÃO UTILITÁRIA PARA RECONSTRUIR O ÍNDICE (Substitui a antiga)
# =====================================================================

def gerar_jsonl_pyserini(dict_entidades, caminho_saida_jsonl, tipo_prefixo="dbr:"):
    """
    Substitui a antiga 'construir_e_salvar_bm25'.
    Prepara o arquivo .jsonl que será lido pelo comando de terminal do Pyserini.
    Mantém o truque de engenharia de dar peso extra (3x) ao nome principal.
    """
    print(f"⏳ Gerando arquivo JSONL para o Pyserini ({len(dict_entidades)} itens)...")
    
    pasta_saida = os.path.dirname(caminho_saida_jsonl)
    if pasta_saida:
        os.makedirs(pasta_saida, exist_ok=True)
        
    with open(caminho_saida_jsonl, 'w', encoding='utf-8') as f:
        for uri, dados in dict_entidades.items():
            
            # Extração do nome dependendo do formato do dicionário original
            if isinstance(dados, str):
                nome = uri.split(":", 1)[-1].replace("_", " ")
                desc = dados
            else:
                nome = dados.get("name", dados.get("label", uri.split(":", 1)[-1].replace("_", " ")))
                desc = dados.get("description", dados.get("descricao", ""))
                
            nome_limpo = nome.replace(tipo_prefixo, "").strip()
            
            # TRUQUE DE ENGENHARIA: Repetimos o nome da entidade 3 vezes 
            # para dar mais peso sintático ao rótulo exato no índice BM25
            partes = [nome_limpo, nome_limpo, nome_limpo]
            if desc:
                partes.append(desc)
                
            texto_otimizado = " ".join(partes)
            
            # O Pyserini EXIGE estritamente as chaves "id" e "contents"
            doc = {
                "id": uri,
                "contents": texto_otimizado
            }
            f.write(json.dumps(doc, ensure_ascii=False) + '\n')
            
    print(f"✅ Arquivo salvo em: {caminho_saida_jsonl}")
    print("💡 Lembrete: Para compilar o índice definitivo no disco, rode no terminal da pasta:")
    print(f"python -m pyserini.index.lucene --collection JsonCollection --input {pasta_saida} --index sua_pasta_de_destino --generator DefaultLuceneDocumentGenerator --threads 4 --storePositions --storeDocvectors --storeRaw")