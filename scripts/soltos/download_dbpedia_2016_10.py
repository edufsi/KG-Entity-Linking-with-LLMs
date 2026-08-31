import os


import time
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

import os
import time
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

def obter_links_ttl_bz2(url_pagina):
    """Raspa a página do Internet Archive e extrai todos os links .ttl.bz2"""
    print(f"🔍 Mapeando arquivos em: {url_pagina}")
    try:
        resposta = requests.get(url_pagina, timeout=15)
        resposta.raise_for_status()
        soup = BeautifulSoup(resposta.text, 'html.parser')
        
        links = []
        for tag_a in soup.find_all('a'):
            href = tag_a.get('href')
            if href and href.endswith('.ttl.bz2'):
                link_completo = urljoin(url_pagina, href)
                if link_completo not in links:
                    links.append(link_completo)
                    
        print(f"🎯 Encontrados {len(links)} arquivos .ttl.bz2 no total.")
        return links
    except Exception as e:
        print(f"❌ Erro ao acessar a página inicial: {e}")
        return []

def filtrar_ja_baixados(links_remotos, pasta_destino):
    """Filtra a lista removendo APENAS arquivos 100% concluídos."""
    if not os.path.exists(pasta_destino):
        os.makedirs(pasta_destino)
        return links_remotos
        
    links_pendentes = []
    
    print(f"📂 Verificando integridade dos arquivos na pasta local '{pasta_destino}'...")
    for url in links_remotos:
        nome_arquivo = url.split('/')[-1]
        caminho_local = os.path.join(pasta_destino, nome_arquivo)
        
        tamanho_local = os.path.getsize(caminho_local) if os.path.exists(caminho_local) else 0
        
        if tamanho_local > 0:
            try:
                # Bate no servidor para descobrir o tamanho real do arquivo
                head = requests.head(url, allow_redirects=True, timeout=10)
                
                # Se for arquivo fantasma (404), já elimina da fila para sempre
                if head.status_code == 404:
                    print(f"   💀 Pulando {nome_arquivo}: ARQUIVO MORTO (HTTP 404).")
                    continue
                
                tamanho_total = int(head.headers.get('Content-Length', 0))
                
                if tamanho_total > 0 and tamanho_local == tamanho_total:
                    print(f"   ⏩ Completo (100%): {nome_arquivo}")
                    continue # Tamanho bateu perfeitamente, não precisa baixar!
                else:
                    print(f"   ⚠️ Incompleto ({tamanho_local / (1024*1024):.1f} MB / {tamanho_total / (1024*1024):.1f} MB): {nome_arquivo}. Adicionando à fila de retomada.")
                    links_pendentes.append(url)
                    
            except Exception as e:
                # Se o servidor não responder agora, coloca na fila por segurança
                print(f"   ❓ Falha ao checar {nome_arquivo} ({e}). Vai para a fila por precaução.")
                links_pendentes.append(url)
        else:
            # Arquivo não existe localmente ou tem 0 bytes
            links_pendentes.append(url)
            
    print(f"📊 Status: {len(links_remotos) - len(links_pendentes)} arquivos ignorados (100% concluídos ou mortos) | {len(links_pendentes)} na fila.")
    return links_pendentes

def baixar_arquivo_com_resume(url, pasta_destino):
    """Tenta baixar o arquivo retomando de onde parou. Retorna True se concluído."""
    nome_arquivo = url.split('/')[-1]
    caminho_local = os.path.join(pasta_destino, nome_arquivo)
    
    tamanho_local = os.path.getsize(caminho_local) if os.path.exists(caminho_local) else 0
    
    try:
        head = requests.head(url, allow_redirects=True, timeout=10)
        
        # Regra de escape para links que morreram durante o loop
        if head.status_code == 404:
            print(f"   💀 ARQUIVO MORTO (HTTP 404): {nome_arquivo}. Descartando.")
            return "MORTO"
            
        if head.status_code not in (200, 206):
            print(f"   ⚠️ Servidor recusou verificação (HTTP {head.status_code}) para {nome_arquivo}")
            return False
            
        tamanho_total = int(head.headers.get('Content-Length', 0))
    except Exception as e:
        print(f"   ⚠️ Falha ao verificar tamanho de {nome_arquivo}: {e}")
        return False

    if tamanho_total > 0 and tamanho_local == tamanho_total:
        print(f"   ✅ {nome_arquivo} já está 100% concluído!")
        return True

    headers = {}
    if tamanho_local > 0:
        headers['Range'] = f'bytes={tamanho_local}-'
        print(f"   🔄 Retomando {nome_arquivo} a partir de {tamanho_local / (1024*1024):.1f} MB...")
    else:
        print(f"   ⬇️ Iniciando {nome_arquivo}...")

    try:
        resposta = requests.get(url, headers=headers, stream=True, timeout=15)
        if resposta.status_code not in (200, 206):
            print(f"   🚫 Erro ao iniciar fluxo para {nome_arquivo} (HTTP {resposta.status_code})")
            return False

        with open(caminho_local, 'ab') as f:
            for chunk in resposta.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
                    
        tamanho_final = os.path.getsize(caminho_local)
        if tamanho_final == tamanho_total or tamanho_total == 0:
            print(f"   🎉 {nome_arquivo} concluído com sucesso!")
            return True
        else:
            print(f"   ⚠️ Conexão caiu antes do fim de {nome_arquivo}. Faltam bytes.")
            return False

    except requests.exceptions.RequestException as e:
        print(f"   🛑 Conexão interrompida em {nome_arquivo}: {str(e).split(':', 1)[0]}")
        return False

def ciclo_eterno_downloads(url_pagina, pasta_destino):
    """Loop imortal que cicla pelos arquivos pendentes até que todos estejam baixados."""
    links_brutos = obter_links_ttl_bz2(url_pagina)
    if not links_brutos:
        print("Nenhum arquivo encontrado. Verifique a URL.")
        return

    # A nova filtragem agora cruza os tamanhos reais
    arquivos_pendentes = filtrar_ja_baixados(links_brutos, pasta_destino)
    
    if not arquivos_pendentes:
        print("\n🏆 Maravilha! Todos os arquivos já estão baixados 100% na pasta.")
        return

    ciclo_num = 1
    
    while arquivos_pendentes:
        print(f"\n" + "="*50)
        print(f"🔄 INICIANDO CICLO {ciclo_num} | Faltam {len(arquivos_pendentes)} arquivos")
        print("="*50)
        
        para_baixar = arquivos_pendentes.copy()
        
        for url_arquivo in para_baixar:
            sucesso = baixar_arquivo_com_resume(url_arquivo, pasta_destino)
            
            # Se terminou com sucesso OU se o arquivo não existe mais (404)
            if sucesso is True or sucesso == "MORTO":
                arquivos_pendentes.remove(url_arquivo)
            else:
                print(f"   ⏭️ Pulando para o próximo da fila...")
                time.sleep(3)
                
        if arquivos_pendentes:
            print(f"\n⏳ Ciclo {ciclo_num} concluído. Aguardando 10s antes do próximo ciclo...")
            time.sleep(10)
            ciclo_num += 1

    print("\n🏆 TODOS OS ARQUIVOS FORAM BAIXADOS COM SUCESSO!")




# --- EXECUÇÃO ---
URL_ALVO = "https://web.archive.org/web/20241213111515/https://downloads.dbpedia.org/2016-10/core/" 
PASTA_DESTINO = "/mnt/d/lcquad_2016_10/core"

ciclo_eterno_downloads(URL_ALVO, PASTA_DESTINO)