import json
import glob
import argparse
import os
import importlib


import sys

# Garante que o Python consiga importar a pasta 'src' estando dentro de 'scripts'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)



def carregar_gabarito(caminho_dataset, dataset_module=None):
    """Carrega o dataset e retorna um dicionário indexado pela pergunta."""
    gabarito = {}
    if not caminho_dataset or not os.path.exists(caminho_dataset):
        return gabarito
        
    print(f"📖 Carregando gabarito de: {caminho_dataset}")
    if dataset_module:
        adapter = importlib.import_module(dataset_module)
        for item in adapter.carregar_dataset(caminho_dataset):
            gabarito[item["pergunta"]] = item.get("uris_esperadas", [])
        return gabarito

    with open(caminho_dataset, 'r', encoding='utf-8') as f:
        dados = json.load(f)
        for item in dados:
            pergunta = item.get("question", item.get("pergunta", ""))
            gabarito[pergunta] = item.get("target_uris", item.get("uris_esperadas", []))

    return gabarito


def processar_jsonl_para_txt(padrao_arquivos, caminho_dataset=None, dataset_module=None):
    # Encontra todos os arquivos JSONL que batem com o padrão
    arquivos = glob.glob(padrao_arquivos)
    
    if not arquivos:
        print(f"❌ Nenhum arquivo encontrado para o padrão: {padrao_arquivos}")
        return

    print(f"🔍 Encontrados {len(arquivos)} arquivos de log para conversão.\n")

    for arquivo_jsonl in arquivos:
        # Cria o nome do arquivo TXT trocando a extensão
        arquivo_txt = os.path.splitext(arquivo_jsonl)[0] + ".txt"
        print(f"⚙️ Convertendo: {os.path.basename(arquivo_jsonl)} -> {os.path.basename(arquivo_txt)}")
        
        try:
            gabarito = carregar_gabarito(caminho_dataset, dataset_module) if caminho_dataset else {}

            with open(arquivo_jsonl, 'r', encoding='utf-8') as f_in, \
                 open(arquivo_txt, 'w', encoding='utf-8') as f_out:
                
                # Escreve um cabeçalho bonito no TXT
                f_out.write(f"==================================================\n")
                f_out.write(f"📄 LOG DE EXECUÇÃO: {os.path.basename(arquivo_jsonl)}\n")
                f_out.write(f"==================================================\n\n")

                for linha in f_in:
                    if not linha.strip():
                        continue
                    
                    try:
                        dados = json.loads(linha)
                    except json.JSONDecodeError:
                        print(f"  ⚠️ Erro de formatação JSON na linha. Ignorando.")
                        continue
                        
                    # Extração segura dos campos
                    pergunta = dados.get("pergunta", "N/A")
                    
                    etapa_1 = dados.get("etapa_1_extracao", {})
                    resposta_llm_1 = etapa_1.get("resposta_bruta_llm", "")
                    entidades_geradas = etapa_1.get("entidades_geradas", [])
                    
                    etapa_2 = dados.get("etapa_2_faiss", dados.get("etapa_2_bm25", dados.get("etapa_2_hibrida", {})))
                    candidatos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                    
                    # CORREÇÃO 1: Evita erro se etapa_3_filtragem for explicitamente None
                    etapa_3 = dados.get("etapa_3_filtragem") or {}
                    uris_finais = etapa_3.get("uris_finais", [])
                    
                    print(pergunta)
                    esperadas = gabarito.get(pergunta, ["N/A (Não encontrado no dataset fornecido)"])
                    print(esperadas)

                    # Escrevendo no formato limpo e legível
                    f_out.write(f"📝 PERGUNTA:\n{pergunta}\n\n")
                    f_out.write(f"🤖 RESPOSTA LLM 1 (Extração Bruta):\n{resposta_llm_1.strip()}\n\n")
                    f_out.write(f"🎯 ENTIDADES GERADAS (Âncora):\n{json.dumps(entidades_geradas, indent=2, ensure_ascii=False)}\n\n")
                    
                    f_out.write(f"🔍 CANDIDATOS RECUPERADOS:\n")
                    
                    # CORREÇÃO 2: Lida com lista plana e lista de listas de forma elegante
                    if candidatos:
                        for i, cand in enumerate(candidatos):
                            if isinstance(cand, list):
                                f_out.write(f"  [Entidade {i+1}]:\n")
                                for sub_cand in cand:
                                    f_out.write(f"    - {sub_cand}\n")
                            else:
                                f_out.write(f"  - {cand}\n")
                    else:
                        f_out.write("  [Nenhum candidato recuperado]\n")

                    f_out.write(f"\n✅ GABARITO:\n")
                    for esp in esperadas:
                        f_out.write(f"  - {esp}\n")
                    
                    # Se não houve etapa 3 (uris_finais vazia e etapa_3 era None), avisa no log
                    if uris_finais:
                        f_out.write(f"\n🎯 URIS FINAIS (Filtro LLM 2):\n{uris_finais}\n")
                    else:
                        f_out.write(f"\n🎯 URIS FINAIS (Filtro LLM 2):\n  [Etapa pulada ou sem resultados]\n")
                        
                    f_out.write("\n" + "-" * 80 + "\n\n")
                    
        except Exception as e:
            print(f"  ⚠️ Erro crítico ao processar {arquivo_jsonl}: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Converte logs JSONL detalhados em TXT legíveis.")
    parser.add_argument("padrao", type=str, help="Padrão de arquivos (ex: './logs/*.jsonl')")
    parser.add_argument("--dataset", type=str, help="Caminho do arquivo JSON de dataset para pegar o gabarito")
    parser.add_argument("--dataset_module", type=str, help="Ex: src.adapters.lcquad ou src.adapters.qald9")

    args = parser.parse_args()
    processar_jsonl_para_txt(args.padrao, args.dataset, args.dataset_module)



# python scripts/converter_logs_para_txt.py resultados/semantica_sem_descricao_primeira_etapa_k_50/*.jsonl --dataset data/raw/lcquad-uris-test-data.json --dataset_module src.adapters.lcquad