import os

# Variáveis de ambiente para evitar brigas entre bibliotecas C++ na CPU (MUITO IMPORTANTE)
os.environ["OMP_NUM_THREADS"] = "8"
os.environ["MKL_NUM_THREADS"] = "8"
os.environ["KMP_DUPLICATE_LIB_OK"] = "True"

import json
import numpy as np
import faiss
import time
import gc
import torch
import ijson
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5" 

# ==============================================================
# 1. GERADOR DE LOTES (AGORA COM CAPACIDADE DE PULO / SKIP)
# ==============================================================
def gerador_de_lotes_json(caminho_entrada, tamanho_lote, usar_descricao, pular_n_itens=0):
    uris, textos = [], []
    itens_ignorados = 0
    
    print(f"📖 Lendo o JSON (Isto pode demorar alguns minutos se o checkpoint for alto)...")
    
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        for uri, item in ijson.kvitems(f, ''):
            # Lógica de retomada rápida
            if itens_ignorados < pular_n_itens:
                itens_ignorados += 1
                continue
                
            if isinstance(item, dict):
                nome = item.get('name', '').strip()
                if usar_descricao:
                    desc = item.get('description', '').strip()
                    texto_limpo = f"{nome} {desc}".strip() if desc else nome
                else:
                    texto_limpo = nome
                    
                if not texto_limpo: 
                    texto_limpo = "empty entity"
                textos.append(texto_limpo)
            else:
                textos.append(str(item))

            uris.append(uri)

            if len(uris) == tamanho_lote:
                yield uris, textos
                uris, textos = [], []
    if uris:
        yield uris, textos

# ==============================================================
# 2. MOTOR GENÉRICO COM SISTEMA DE CHECKPOINT
# ==============================================================
def construir_faiss_generico(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote, batch_size, usar_descricao):
    arquivo_dados_disco = caminho_faiss.replace('.faiss', '.ivfdata')
    if arquivo_dados_disco == caminho_faiss:
        arquivo_dados_disco += ".ivfdata"
        
    arquivo_checkpoint = caminho_faiss + ".checkpoint"

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"\n⚡ Dispositivo detectado para Embeddings: {device.upper()}")
    
    print("🧠 1. Carregando o modelo de linguagem na GPU...")
    modelo = SentenceTransformer(BGE_MODEL_NAME, device=device)
    dimensao = modelo.get_sentence_embedding_dimension() # 768
    
    total_processado = 0
    treinado = False
    
    # --- SISTEMA DE RESGATE DE QUEDA DE ENERGIA ---
    if os.path.exists(caminho_faiss) and os.path.exists(arquivo_checkpoint):
        print(f"🔄 CHECKPOINT ENCONTRADO! Tentando retomar de onde parou...")
        try:
            with open(arquivo_checkpoint, 'r') as f_chk:
                total_processado = int(f_chk.read().strip())
            
            # Carrega a alma do FAISS (que magicamente se reconecta ao .ivfdata)
            index_faiss = faiss.read_index(caminho_faiss)
            treinado = True
            print(f"✅ Recuperação concluída! Retomando a partir da entidade {total_processado}.")
            
            # Se for escrever o mapping, abre no modo 'append' (acrescentar)
            escrever_mapping = True
            f_mapping = open(caminho_mapping, 'a', encoding='utf-8')
            primeiro_lote = False # Muito importante para a formatação do JSON
            
        except Exception as e:
            print(f"❌ Falha ao carregar checkpoint. O índice pode estar corrompido: {e}")
            return
    else:
        print("📦 2. Configurando a estrutura nova do FAISS (IVF-PQ)...")
        nlist = 8192  
        
        # 🌟 O ESTADO DA ARTE PARA 32GB DE RAM
        m = 384 # Resolução altíssima! Ocupará ~17.2 GB em disco/RAM
        bits_per_code = 8
        
        quantizer = faiss.IndexFlatIP(dimensao)

        # Se não der certo tentar a SQ
        index_faiss = faiss.IndexIVFPQ(quantizer, dimensao, nlist, m, bits_per_code, faiss.METRIC_INNER_PRODUCT)
        
        # Limpa restos de testes antigos se houver
        if os.path.exists(arquivo_dados_disco): os.remove(arquivo_dados_disco)
        
        escrever_mapping = True
        f_mapping = open(caminho_mapping, 'w', encoding='utf-8')
        f_mapping.write('[')
        primeiro_lote = True

    print(f"🚀 3. Iniciando processamento (Lotes de {tamanho_lote})...")
    inicio_tempo = time.time()
    
    tamanho_treino_necessario = 325_000 
    vetores_para_treino = []
    qnt_treino_acumulado = 0

    pbar = tqdm(desc="Vetorizando Entidades", unit=" itens", initial=total_processado, total=None)

    for uris_lote, textos_lote in gerador_de_lotes_json(caminho_entrada, tamanho_lote, usar_descricao, pular_n_itens=total_processado):
        if escrever_mapping:
            for i, uri in enumerate(uris_lote):
                prefixo = "" if primeiro_lote and i == 0 else ","
                f_mapping.write(f'{prefixo}"{uri}"')
        
        primeiro_lote = False

        embeddings_lote = modelo.encode(
            textos_lote, batch_size=batch_size, show_progress_bar=False, normalize_embeddings=True
        )
        
        # FASE DE TREINAMENTO (Ignorada se retomando de um checkpoint)
        if not treinado:
            vetores_para_treino.append(embeddings_lote)
            qnt_treino_acumulado += len(embeddings_lote)
            
            pbar.write(f"   📊 Acumulando para treino... {qnt_treino_acumulado}/{tamanho_treino_necessario}")
            
            if qnt_treino_acumulado >= tamanho_treino_necessario:
                pbar.write("\n   ⚙️ PREPARANDO TREINO: Limpando VRAM...")
                matriz_treino = np.vstack(vetores_para_treino).astype(np.float32)
                del vetores_para_treino
                gc.collect()
                if torch.cuda.is_available(): torch.cuda.empty_cache()
                
                pbar.write("   ⚡ TREINANDO O ÍNDICE NA CPU...")
                faiss.omp_set_num_threads(8)
                index_faiss.train(matriz_treino)
                
                invlists = faiss.OnDiskInvertedLists(index_faiss.nlist, index_faiss.code_size, arquivo_dados_disco)
                index_faiss.replace_invlists(invlists)
                
                pbar.write("   ➕ Injetando lote de treino direto no SSD...")
                index_faiss.add(matriz_treino)
                
                treinado = True
                del matriz_treino
                gc.collect()
        else:
            # Injeta direto no disco
            index_faiss.add(embeddings_lote)
        
        total_processado += len(uris_lote)
        pbar.update(len(uris_lote))
        
        del uris_lote, textos_lote, embeddings_lote
        gc.collect()
        if torch.cuda.is_available(): torch.cuda.empty_cache()

        # --- O SALVA-VIDAS (Salva o Checkpoint ao fim de cada lote) ---
        if treinado:
            # Salvar o arquivo pequeno .faiss (Metadados) é muito rápido
            faiss.write_index(index_faiss, caminho_faiss)
            with open(arquivo_checkpoint, 'w') as f_chk:
                f_chk.write(str(total_processado))
            # Garantir que o mapping escrito até agora vá pro HD
            if escrever_mapping:
                f_mapping.flush()
                os.fsync(f_mapping.fileno())

    # Finalização segura
    if escrever_mapping:
        f_mapping.write(']')
        f_mapping.close()
    
    # Remove o checkpoint, pois acabou!
    if os.path.exists(arquivo_checkpoint):
        os.remove(arquivo_checkpoint)

    pbar.close()

    print("\n🧹 4. Liberando memória final...")
    del modelo
    gc.collect()
    if torch.cuda.is_available(): torch.cuda.empty_cache()

    tempo_total = time.time() - inicio_tempo
    print(f"🎉 Sucesso total! {total_processado} entidades processadas em {tempo_total / 3600:.2f} horas.")

# ==============================================================
# 3. INTERFACES PARA O PREPARAR_BASE.PY
# ==============================================================
def construir_faiss_em_lotes(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote=100000, batch_size=256):
    print(f"\n[Índice Completo] Iniciando pipeline de vetorização...")
    construir_faiss_generico(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote, batch_size, usar_descricao=True)

def construir_faiss_apenas_nomes_em_lotes(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote=100000, batch_size=256):
    print(f"\n[Índice Nomes] Iniciando pipeline de vetorização (Apenas Nomes)...")
    construir_faiss_generico(caminho_entrada, caminho_mapping, caminho_faiss, tamanho_lote, batch_size, usar_descricao=False)