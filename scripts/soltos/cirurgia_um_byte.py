import os

def cirurgia_de_um_byte(caminho_arquivo):
    print(f"🩺 Iniciando escaneamento cirúrgico em: {caminho_arquivo}")
    alvo = b'"Q62707823":'
    tamanho_chunk = 1024 * 1024 * 10 # Lê em blocos de 10 MB para ser rápido
    
    with open(caminho_arquivo, 'r+b') as f:
        offset = 0
        chunk_anterior = b''
        
        while True:
            chunk_atual = f.read(tamanho_chunk)
            if not chunk_atual:
                break
                
            # Juntamos o chunk anterior e o atual para garantir que o alvo 
            # não seja cortado exatamente na divisão da leitura
            janela = chunk_anterior + chunk_atual
            idx = janela.find(alvo)
            
            if idx != -1:
                pos_absoluta = offset - len(chunk_anterior) + idx
                print(f"🎯 ID problemático encontrado no byte: {pos_absoluta}")
                
                # Olhamos para trás (byte a byte) a partir do ID para encontrar o '}'
                for i in range(idx - 1, -1, -1):
                    if janela[i:i+1] == b'}':
                        # Encontramos onde o item anterior terminou!
                        pos_espaco_em_branco = offset - len(chunk_anterior) + i + 1
                        caractere_alvo = janela[i+1:i+2]
                        
                        # Vamos garantir que estamos sobrescrevendo um espaço, tab ou quebra de linha
                        if caractere_alvo in [b' ', b'\t', b'\n', b'\r']:
                            print(f"🛠️ Injetando a vírgula no lugar do espaço (byte {pos_espaco_em_branco})...")
                            f.seek(pos_espaco_em_branco)
                            f.write(b',')
                            print("✅ Cirurgia realizada com sucesso! O arquivo foi salvo in-place.")
                            return
                        else:
                            print(f"❌ Abortando: O caractere após o '}}' não é um espaço seguro para sobrescrever. É: {caractere_alvo}")
                            return
                            
            offset += len(chunk_atual)
            chunk_anterior = chunk_atual
            
        print("❌ O ID 'Q62707823' não foi encontrado no arquivo.")

if __name__ == "__main__":
    ARQUIVO = "/mnt/d/wikidata-dump-formatado-2018-12-17.json"
    cirurgia_de_um_byte(ARQUIVO)