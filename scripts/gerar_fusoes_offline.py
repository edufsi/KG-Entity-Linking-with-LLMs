import json
from itertools import zip_longest
import argparse
import sys

def intercalar_duas_listas(lista1, lista2, max_k):
    """Intercala duas listas, removendo duplicatas e respeitando o limite max_k."""
    fundida = []
    # zip_longest permite intercalar mesmo se uma lista for menor que a outra
    for item1, item2 in zip_longest(lista1, lista2):
        if item1 is not None and item1 not in fundida:
            fundida.append(item1)
            if len(fundida) >= max_k: break
            
        if item2 is not None and item2 not in fundida:
            fundida.append(item2)
            if len(fundida) >= max_k: break
            
    return fundida

def gerar_fusao_tardia(arquivo_log_1, arquivo_log_2, arquivo_saida, max_k=50):
    print(f"📖 Lendo Log 1: {arquivo_log_1}")
    print(f"📖 Lendo Log 2: {arquivo_log_2}")
    
    linhas_1 = open(arquivo_log_1, 'r', encoding='utf-8').readlines()
    linhas_2 = open(arquivo_log_2, 'r', encoding='utf-8').readlines()
    
    if len(linhas_1) != len(linhas_2):
        print("❌ ERRO: Os arquivos têm números diferentes de linhas!")
        sys.exit(1)
        
    print(f"⚙️ Processando e fundindo {len(linhas_1)} perguntas (K máximo: {max_k})...")
    
    with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
        for idx, (linha1, linha2) in enumerate(zip(linhas_1, linhas_2)):
            log1 = json.loads(linha1)
            log2 = json.loads(linha2)
            
            # 1. VERIFICAÇÃO DE INTEGRIDADE
            if log1["pergunta"] != log2["pergunta"]:
                print(f"❌ ERRO na linha {idx+1}: As perguntas não batem!")
                sys.exit(1)
                
            # Verifica se a LLM gerou as mesmas extrações para poder fundir coerentemente
            if log1["etapa_1_extracao"]["entidades_geradas"] != log2["etapa_1_extracao"]["entidades_geradas"]:
                print(f"⚠️ AVISO na linha {idx+1}: As extrações divergem. Fundindo mesmo assim...")
            
            # 2. FUSÃO DOS CANDIDATOS (Para cada entidade extraída)
            cands_1 = log1["etapa_2_faiss"]["lista_candidatos_recuperados"]
            cands_2 = log2["etapa_2_faiss"]["lista_candidatos_recuperados"]
            
            cands_fundidos = []
            for sublist1, sublist2 in zip(cands_1, cands_2):
                fundida = intercalar_duas_listas(sublist1, sublist2, max_k)
                cands_fundidos.append(fundida)
                
            # 3. FUSÃO DO DICIONÁRIO DE CORTE (União dos dois dicionários)
            dict_corte_fundido = log1["etapa_2_faiss"].get("dicionario_contexto_corte", {}).copy()
            dict_corte_fundido.update(log2["etapa_2_faiss"].get("dicionario_contexto_corte", {}))
            
            # 4. MONTAR O NOVO LOG
            novo_log = {
                "pergunta": log1["pergunta"],
                "etapa_1_extracao": log1["etapa_1_extracao"], # Mantém do log 1 (devem ser iguais)
                "etapa_2_faiss": {
                    "lista_candidatos_recuperados": cands_fundidos,
                    "dicionario_contexto_corte": dict_corte_fundido
                },
                "etapa_3_filtragem": log1.get("etapa_3_filtragem", None)
            }
            
            f_out.write(json.dumps(novo_log, ensure_ascii=False) + "\n")
            
    print(f"✅ Fusão concluída com sucesso! Salvo em: {arquivo_saida}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Realiza Late Fusion offline a partir de 2 logs.")
    parser.add_argument("--log1", required=True, help="Caminho do log da Estratégia 1 (ex: Descritivo)")
    parser.add_argument("--log2", required=True, help="Caminho do log da Estratégia 2 (ex: Nominal)")
    parser.add_argument("--out", required=True, help="Caminho para salvar o log Híbrido")
    parser.add_argument("--k", type=int, default=50, help="Top-K máximo após a fusão")
    args = parser.parse_args()
    
    gerar_fusao_tardia(args.log1, args.log2, args.out, args.k)