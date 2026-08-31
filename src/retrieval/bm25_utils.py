import os
import json
import subprocess
import shutil

def carregar_indice_bm25(caminho_indice_lucene):
    """
    Conecta ao índice Lucene salvo no disco via Pyserini.
    A inicialização é quase instantânea e não consome RAM.
    """
    if not os.path.exists(caminho_indice_lucene):
        raise FileNotFoundError(f"Índice Lucene não encontrado em: {caminho_indice_lucene}")

    try:
        from pyserini.search.lucene import LuceneSearcher
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "Dependencia ausente: pyserini. Instale as dependencias do requirements.txt "
            "para usar o metodo hibrido BM25/Lucene."
        ) from exc

    print(f"⚡ Conectando ao índice Lucene em: {caminho_indice_lucene}...")
    searcher = LuceneSearcher(caminho_indice_lucene)
    searcher.set_language('en') 
    return searcher


def buscar_bm25(query, searcher, top_k=10, retornar_detalhes=False):
    """
    Executa a busca lexical ultra-rápida direto no disco.
    Se retornar_detalhes=True, devolve um dicionário com score e raw_name 
    para permitir a verificação de 'Match Exato'.
    """
    if not query or not searcher:
        return []

    candidatos = []
    try:
        hits = searcher.search(query, k=top_k)
        for hit in hits:
            if retornar_detalhes:
                # Extrai o documento original salvo no índice
                try:
                    doc_original = json.loads(hit.raw)
                    nome_banco = doc_original.get("raw_name", "")
                except:
                    nome_banco = ""
                
                # Validação de Match Exato (ignorando maiúsculas/minúsculas)
                is_exact_match = (query.lower() == nome_banco.lower()) if nome_banco else False
                
                candidatos.append({
                    "uri": hit.docid,
                    "score": hit.score,
                    "nome": nome_banco,
                    "exact_match": is_exact_match
                })
            else:
                candidatos.append(hit.docid)
                
    except Exception as e:
        print(f"⚠️ Erro na busca BM25 Pyserini: {e}")
        
    return candidatos


# =====================================================================
# FUNÇÃO AUTOMATIZADA PARA RECONSTRUIR O ÍNDICE
# =====================================================================

def construir_e_salvar_bm25(gerador_entidades, caminho_indice_destino, tipo_prefixo="dbr:", apenas_nome=False):
    """
    Lê os dados sem estourar a RAM, gera o JSONL temporário e aciona
    o compilador do Pyserini via terminal de forma 100% automática.
    
    Args:
        apenas_nome (bool): Se True, indexa apenas o nome (ideal para busca exata). 
                            Se False, indexa nome + descrição.
    """
    pasta_temp_jsonl = f"{caminho_indice_destino}_temp_jsonl"
    os.makedirs(pasta_temp_jsonl, exist_ok=True)
    arquivo_jsonl = os.path.join(pasta_temp_jsonl, "documentos.jsonl")
    
    modo_texto = "APENAS NOME" if apenas_nome else "NOME + DESCRIÇÃO"
    print(f"⏳ Gerando arquivo JSONL otimizado ({modo_texto}) para o Pyserini...")
    
    contagem = 0
    with open(arquivo_jsonl, 'w', encoding='utf-8') as f:
        for uri, dados in gerador_entidades:
            
            if isinstance(dados, str):
                nome = uri.split(":", 1)[-1].replace("_", " ")
                desc = dados
            else:
                nome = dados.get("name", dados.get("label", uri.split(":", 1)[-1].replace("_", " ")))
                desc = dados.get("description", dados.get("descricao", ""))
                
            nome_limpo = nome.replace(tipo_prefixo, "").strip()
            
            if apenas_nome:
                # O texto de busca será estritamente o nome
                texto_otimizado = nome_limpo
            else:
                # TRUQUE DE ENGENHARIA: Peso sintático 3x no nome + descrição
                partes = [nome_limpo, nome_limpo, nome_limpo]
                if desc:
                    partes.append(desc)
                texto_otimizado = " ".join(partes)
            
            doc = {
                "id": uri,
                "contents": texto_otimizado, # O que o Pyserini usa para buscar
                "raw_name": nome_limpo       # Sempre salvo para a checagem exata pós-busca
            }
            f.write(json.dumps(doc, ensure_ascii=False) + '\n')
            contagem += 1
            
    print(f"✅ Arquivo JSONL concluído com {contagem} documentos gerados.")
    
    print(f"⚙️ Compilando índice Lucene no disco (Isso pode levar alguns minutos)...")
    
    comando_pyserini = [
        "python3", "-m", "pyserini.index.lucene",
        "--collection", "JsonCollection",
        "--input", pasta_temp_jsonl,
        "--index", caminho_indice_destino,
        "--generator", "DefaultLuceneDocumentGenerator",
        "--threads", "4",
        "--storePositions", "--storeDocvectors", "--storeRaw"
    ]
    
    try:
        subprocess.run(comando_pyserini, check=True)
        print(f"🎉 Índice BM25 compilado com sucesso em: {caminho_indice_destino}")
    except subprocess.CalledProcessError as e:
        print(f"❌ Erro crítico ao compilar o índice Pyserini. Código: {e.returncode}")
        raise e
    finally:
        if os.path.exists(pasta_temp_jsonl):
            shutil.rmtree(pasta_temp_jsonl)
            print("🧹 Arquivos temporários JSONL foram removidos do disco.")
