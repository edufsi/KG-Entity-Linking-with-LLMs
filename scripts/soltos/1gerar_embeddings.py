import torch
import ijson
import numpy as np
import os
import glob
import time
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5"
PASTA_TEMP = "/mnt/d/temp_embeddings"

ENTRADA_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata-dump-formatado-2018-12-17.json"
MAPPING_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata-2018-12-17-mapping.json"
SAIDA_FAISS_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata_2018_12_entities_faiss.faiss"
SAIDA_DADOS_DISCO_ENTIDADES_LCQUAD2 = "/mnt/d/wikidata_2018_12_entities.ivfdata"

os.makedirs(PASTA_TEMP, exist_ok=True)

def gerador_de_lotes_json(caminho_entrada, tamanho_lote):
    uris, textos = [], []
    with open(caminho_entrada, 'r', encoding='utf-8') as f:
        for uri, item in ijson.kvitems(f, ''):
            uris.append(uri)
            if isinstance(item, dict):
                nome = item.get('name', '').strip()
                desc = item.get('description', '').strip()
                textos.append(f"{nome}: {desc}" if desc else nome)
            else:
                textos.append(str(item))
            if len(uris) == tamanho_lote:
                yield uris, textos
                uris, textos = [], []
    if uris: yield uris, textos

# --- LÓGICA DE RETOMADA (RESUME) ---
arquivos_existentes = sorted(
    glob.glob(f"{PASTA_TEMP}/lote_*.npy"), 
    key=lambda x: int(os.path.basename(x).replace('lote_', '').replace('.npy', ''))
)

lotes_concluidos = 0

if arquivos_existentes:
    # O último arquivo provavelmente corrompeu por falta de espaço. Vamos deletá-lo por segurança.
    ultimo_arquivo = arquivos_existentes[-1]
    print(f"⚠️ Removendo o último lote possivelmente corrompido: {ultimo_arquivo}")
    os.remove(ultimo_arquivo)
    
    # Atualiza a contagem de lotes válidos
    lotes_concluidos = len(arquivos_existentes) - 1
    print(f"✅ Encontrados {lotes_concluidos} lotes intactos no disco. Entrando em modo Fast-Forward...")

print("🧠 Carregando modelo na GPU...")
modelo = SentenceTransformer(BGE_MODEL_NAME, device="cuda")

inicio = time.time()
lote_id = 0
total_gerado = 0

# Duas barras de progresso: uma pra mostrar a velocidade de pulo, outra pra GPU
pbar = tqdm(desc="Lendo JSON / Processando", unit=" itens", total=None)

# Recriamos o arquivo de mapping do zero, mas vamos preenchê-lo super rápido no fast-forward
with open(MAPPING_ENTIDADES_LCQUAD2, "w", encoding="utf-8") as f_map:
    f_map.write("[\n")
    
    for uris, textos in gerador_de_lotes_json(ENTRADA_ENTIDADES_LCQUAD2, 100000):
        
        # Sempre reconstruímos o arquivo de mapping sequencialmente
        for i, uri in enumerate(uris):
            virgula = "," if not (lote_id == 0 and i == 0) else ""
            f_map.write(f'{virgula}\n  "{uri}"')
            
        if lote_id < lotes_concluidos:
            # FAST-FORWARD: O arquivo .npy já existe no disco, não precisamos da GPU!
            pass
        else:
            # RETOMADA REAL: A partir daqui, a GPU volta a trabalhar
            if lote_id == lotes_concluidos:
                pbar.set_description("Gerando Embeddings (GPU)")
                
            embeddings = modelo.encode(textos, batch_size=256, show_progress_bar=False, normalize_embeddings=True)
            np.save(f"{PASTA_TEMP}/lote_{lote_id}.npy", embeddings.astype(np.float32))
            
        total_gerado += len(uris)
        pbar.update(len(uris))
        lote_id += 1

    f_map.write("\n]")

pbar.close()
print(f"🎉 Sucesso! {total_gerado} embeddings processados em {(time.time()-inicio)/60:.2f} min.")