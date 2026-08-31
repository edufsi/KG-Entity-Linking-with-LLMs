import json
import os

def fundir_patch_no_json_gigante(caminho_patch, caminho_gigante):
    print(f"📂 1. Lendo o arquivo de patch (menor): {caminho_patch}")
    with open(caminho_patch, 'r', encoding='utf-8') as f:
        dados_patch = json.load(f)
        
    if not dados_patch:
        print("O arquivo de patch está vazio. Nenhuma ação necessária.")
        return

    print(f"🔧 2. Injetando {len(dados_patch)} itens em streaming no gigante: {caminho_gigante}")
    
    # Passo A: Removemos o '}' final do arquivo gigante de forma segura lendo o final do arquivo
    with open(caminho_gigante, 'rb+') as f:
        f.seek(0, os.SEEK_END)
        tamanho = f.tell()
        
        ponteiro = tamanho - 1
        while ponteiro >= 0:
            f.seek(ponteiro)
            char = f.read(1)
            if char == b'}':
                f.seek(ponteiro)
                f.truncate()
                break
            ponteiro -= 1

    # Passo B: Abre em modo append ('a') para escrever os novos itens no final
    with open(caminho_gigante, 'a', encoding='utf-8') as f:
        for uri, conteudo in dados_patch.items():
            item_str = json.dumps({uri: conteudo}, ensure_ascii=False, indent=2)
            miolo = item_str.strip()[1:-1].strip()
            
            # CORREÇÃO AQUI: Adicionamos a vírgula logo antes do miolo de cada item
            f.write(f",\n  {miolo}\n")
            
        # Fecha a estrutura global do JSON gigante reinserindo a chave de fechamento
        f.write("}\n")

    print(f"🎉 Fusão concluída com sucesso! O arquivo '{caminho_gigante}' foi atualizado com as vírgulas corretas.")