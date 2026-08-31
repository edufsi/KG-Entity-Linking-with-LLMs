import ijson
import time

def validar_json(caminho_arquivo):
    print(f"🔍 Iniciando validação estrutural de: {caminho_arquivo}")
    contador = 0
    ultima_uri = None
    inicio = time.time()

    try:
        # Abrimos o arquivo para leitura iterativa
        with open(caminho_arquivo, 'r', encoding='utf-8') as f:
            for uri, item in ijson.kvitems(f, ''):
                ultima_uri = uri
                contador += 1
                
                # Feedback visual a cada 1 milhão de itens para saber que não travou
                if contador % 1000000 == 0:
                    tempo_gasto = (time.time() - inicio) / 60
                    print(f"✅ {contador} itens validados... ({tempo_gasto:.2f} min)")

        print(f"🎉 Validação concluída! O JSON está 100% íntegro. Total: {contador} itens.")
        
    except ijson.common.IncompleteJSONError as e:
        print("\n" + "="*50)
        print("❌ ERRO DE SINTAXE ENCONTRADO NO JSON!")
        print("="*50)
        print(f"📍 Último item lido com sucesso: {ultima_uri}")
        print(f"🔢 O erro aconteceu logo após o item de número: {contador}")
        print(f"🛑 Detalhe do parser:\n{e}")
        print("-" * 50)
        print(f"💡 DICA PARA CORREÇÃO:")
        print(f"O erro está no item IMEDIATAMENTE DEPOIS do '{ultima_uri}'.")
        print("Use um comando como `grep` ou `sed` no terminal para buscar por esse ID e consertar o texto em volta dele.")

# Execute a função apontando para o seu arquivo
if __name__ == "__main__":
    ARQUIVO = "/mnt/d/wikidata-dump-formatado-2018-12-17.json"
    validar_json(ARQUIVO)