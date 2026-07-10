import os
import glob
import argparse
import subprocess

def executar_avaliacoes_em_lote(pasta_saida):
    # 1. Cria a pasta de saída se ela não existir
    if not os.path.exists(pasta_saida):
        os.makedirs(pasta_saida)
        print(f"📂 Pasta criada: {pasta_saida}")

    # 2. Busca todos os arquivos que casam com o padrão "resultados_*.json"
    arquivos_resultados = glob.glob("resultados_*.json")

    if not arquivos_resultados:
        print("⚠️ Nenhum arquivo 'resultados_*.json' encontrado neste diretório.")
        return

    print(f"🔍 Encontrados {len(arquivos_resultados)} arquivos para avaliação.\n")

    # 3. Faz o loop chamando o script de métricas para cada arquivo
    for arquivo in arquivos_resultados:
        nome_base = os.path.basename(arquivo)
        
        # Cria um nome bonito extraindo a parte do meio (ex: "dados_purgados_trie")
        nome_sem_extensao = nome_base.replace("resultados_", "").replace(".json", "")
        
        # Define o caminho do TXT final dentro da pasta
        caminho_saida = os.path.join(pasta_saida, f"relatorio_{nome_sem_extensao}.txt")
        
        # Formata um título bonito para o cabeçalho do TXT
        titulo = f"Avaliação: {nome_sem_extensao.replace('_', ' ').title()}"
        descricao = f"Execução em lote a partir do arquivo {nome_base}"

        print(f"⏳ Processando: {nome_base} -> {caminho_saida}")

        # Monta o comando do terminal
        # OBS: Se você usa python3.9 no WSL, troque "python" por "python3.9" abaixo
        comando = [
            "python", "avaliar_metricas.py",
            "--resultados", arquivo,
            "--saida", caminho_saida,
            "--titulo", titulo,
            "--descricao", descricao
        ]

        # Roda o comando e espera terminar
        try:
            subprocess.run(comando, check=True)
        except subprocess.CalledProcessError as e:
            print(f"❌ Erro ao processar o arquivo {arquivo}. Detalhes: {e}")

    print(f"\n✅ Concluído! Todos os {len(arquivos_resultados)} relatórios estão na pasta '{pasta_saida}'.")

if __name__ == "__main__":
    # Recebe o nome da pasta de gravação via linha de comando
    parser = argparse.ArgumentParser(description="Roda avaliações de todos os JSONs em lote.")
    parser.add_argument("diretorio", type=str, help="Nome do diretório onde os relatórios serão salvos")
    
    args = parser.parse_args()
    
    executar_avaliacoes_em_lote(args.diretorio)