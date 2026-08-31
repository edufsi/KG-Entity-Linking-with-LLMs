import json
import argparse
import os
import matplotlib.pyplot as plt

def gerar_grafico_recall_k(arquivos, legendas, titulo, arquivo_saida):
    # Configura o tamanho e o estilo do gráfico
    plt.figure(figsize=(10, 6))
    
    # Se o usuário não forneceu legendas suficientes, usa o nome do arquivo como fallback
    if not legendas or len(legendas) != len(arquivos):
        print("⚠️ Número de legendas diferente do número de arquivos. Usando nomes dos arquivos.")
        legendas = [os.path.basename(arq).replace(".json", "") for arq in arquivos]

    marcadores = ['o', 's', '^', 'D', 'v', '<', '>'] # Diferentes marcadores para as linhas

    for idx, (arquivo, legenda) in enumerate(zip(arquivos, legendas)):
        if not os.path.exists(arquivo):
            print(f"❌ Arquivo não encontrado: {arquivo}. Pulando...")
            continue

        try:
            with open(arquivo, 'r', encoding='utf-8') as f:
                dados = json.load(f)
            
            bloco_recuperacao = dados["resultados_finais_MACRO"]["recuperacao_candidatos"]
            
            # Extrai os valores numéricos do "@K" e ordena (garante que @2 venha antes de @10)
            ks_numericos = sorted([int(k.replace("@", "")) for k in bloco_recuperacao.keys()])
            
            # Monta a lista de recalls na mesma ordem dos Ks
            recalls = [bloco_recuperacao[f"@{k}"]["recall"] for k in ks_numericos]

            # Plota a linha para este arquivo
            marcador = marcadores[idx % len(marcadores)]
            plt.plot(ks_numericos, recalls, marker=marcador, markersize=4, linewidth=2, label=legenda)
            
        except KeyError as e:
            print(f"⚠️ Erro ao ler a estrutura do arquivo {arquivo}. Chave ausente: {e}")
        except Exception as e:
            print(f"⚠️ Erro inesperado com o arquivo {arquivo}: {e}")


    # Estilização do gráfico
    if titulo:
        plt.title(f"{titulo} - Variação do Recall@K", fontsize=14, fontweight='bold')
    else:
        plt.title("Variação do Recall@K", fontsize=14, fontweight='bold')
    plt.xlabel("K (Quantidade de Candidatos Recuperados)", fontsize=12)
    plt.ylabel("Recall (Revocação das Entidades)", fontsize=12)
    
    # Força o eixo Y a mostrar de 0 até 1.0 (ou o máximo atingido) para dar perspectiva
    plt.ylim(0, 1.05) 
    
    # Adiciona uma grade de fundo para facilitar a leitura
    plt.grid(True, linestyle='--', alpha=0.6)
    
    # Adiciona a legenda no canto inferior direito
    plt.legend(loc="lower right", fontsize=10)
    
    plt.tight_layout()

    # Salva o gráfico em alta resolução
    plt.savefig(arquivo_saida, dpi=300)
    print(f"\n✅ Gráfico salvo com sucesso em: {arquivo_saida}")
    
    # Mostra o gráfico na tela (se estiver rodando em interface gráfica)
    plt.show()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gera um gráfico comparativo de Recall@K de vários arquivos JSON.")
    
    parser.add_argument(
        "--arquivos", 
        nargs='+', 
        required=True, 
        help="Caminhos dos arquivos metricas.json separados por espaço."
    )
    
    parser.add_argument(
        "--legendas", 
        nargs='+', 
        required=False, 
        help="Legendas correspondentes a cada arquivo (entre aspas), separadas por espaço."
    )
    
    parser.add_argument(
        "--saida", 
        type=str, 
        default="grafico_recall_k.png", 
        help="Nome do arquivo de imagem a ser salvo (padrão: grafico_recall_k.png)."
    )

    parser.add_argument(
        "--titulo",
        type=str,
        default="",
    )

    args = parser.parse_args()
    gerar_grafico_recall_k(args.arquivos, args.legendas, args.titulo, args.saida)