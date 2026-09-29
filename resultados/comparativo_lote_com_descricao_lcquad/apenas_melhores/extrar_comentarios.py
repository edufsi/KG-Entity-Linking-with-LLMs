def extrair_linhas_com_asteriscos(nome_arquivo):
    linhas_encontradas = []
    
    try:
        # O encoding 'utf-8' evita problemas com acentuação e caracteres especiais
        with open(nome_arquivo, 'r', encoding='utf-8') as arquivo:
            for linha in arquivo:
                # Verifica se a sequência exata "***" está na linha atual
                if "***" in linha:
                    # .strip() remove espaços extras e quebras de linha (\n) do final
                    linhas_encontradas.append(linha.strip())
                    
        return linhas_encontradas
        
    except FileNotFoundError:
        print(f"Erro: O arquivo '{nome_arquivo}' não foi encontrado.")
        return None
    except Exception as e:
        print(f"Ocorreu um erro inesperado: {e}")
        return None

# ==========================================
# Exemplo de como usar o script
# ==========================================

# Substitua pelo caminho/nome do seu arquivo txt
caminho_do_seu_arquivo = 'resultados/comparativo_lote_com_descricao_lcquad/apenas_melhores/RELATORIO_COMPARATIVO_LOTE.txt' 

resultado = extrair_linhas_com_asteriscos(caminho_do_seu_arquivo)

# Exibe os resultados no terminal
if resultado:
    print(f"Foram encontradas {len(resultado)} linha(s) com '***':\n")
    for linha in resultado:
        print(linha)
elif resultado is not None:
    print("Nenhuma linha contendo '***' foi encontrada no arquivo.")