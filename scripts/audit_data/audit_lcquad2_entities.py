import json
import re

def audit_lcquad2_entities(arquivo_perguntas, arquivo_entidades, arquivo_relatorio):
    print(f"Carregando perguntas de {arquivo_perguntas}...")
    with open(arquivo_perguntas, 'r', encoding='utf-8') as f:
        perguntas = json.load(f)

    # Passo 1: Descobrir quais Q-IDs nós realmente precisamos procurar
    qids_necessarios = set()
    for p in perguntas:
        for uri in p.get("target_entities", []):
            # Extrai apenas o ID (ex: Q6256) da URI completa
            qid = uri.split("/")[-1]
            qids_necessarios.add(qid)
            
    print(f"Total de entidades únicas a serem verificadas: {len(qids_necessarios)}")
    
    # Passo 2: Varrer o arquivo de entidades de forma segura para a RAM (linha por linha)
    print(f"Buscando entidades no índice {arquivo_entidades} (isso pode levar alguns minutos)...")
    qids_encontrados = set()
    
    # RegEx para capturar a chave no início da linha (ex:   "Q31": {"name":...)
    regex_chave = re.compile(r'^\s*"([^"]+)"\s*:')
    
    with open(arquivo_entidades, 'r', encoding='utf-8') as f:
        for linha in f:
            match = regex_chave.match(linha)
            if match:
                qid = match.group(1)
                
                if qid in qids_necessarios:
                    qids_encontrados.add(qid)
                    
                    # Otimização: se já achamos todas as entidades necessárias, podemos parar a busca
                    if len(qids_encontrados) == len(qids_necessarios):
                        print("Todas as entidades necessárias já foram encontradas no índice. Interrompendo a leitura.")
                        break

    # Passo 3: Auditar as perguntas e gerar as métricas
    print("Gerando relatório de auditoria...")
    total_perguntas = len(perguntas)
    cobertura_total_perguntas = 0
    uris_avaliadas = 0
    uris_encontradas_no_indice = 0
    falha_extracao = []

    for p in perguntas:
        todas_entidades_encontradas = True
        
        for uri in p.get("target_entities", []):
            uris_avaliadas += 1
            qid = uri.split("/")[-1]
            
            if qid in qids_encontrados:
                uris_encontradas_no_indice += 1
            else:
                todas_entidades_encontradas = False
                falha_extracao.append({
                    "id": p.get("id"),
                    "uri": uri, 
                    "question": p.get("question")
                })
                
        # A pergunta só conta como "coberta" se o índice tiver TODAS as entidades exigidas por ela
        if todas_entidades_encontradas:
            cobertura_total_perguntas += 1

    # Passo 4: Estruturar e salvar o relatório
    relatorio = {
        "total_perguntas": total_perguntas,
        "cobertura_total_perguntas": cobertura_total_perguntas,
        "uris_avaliadas": uris_avaliadas,
        "uris_encontradas_no_indice": uris_encontradas_no_indice,
        "falha_extracao": falha_extracao
    }

    with open(arquivo_relatorio, 'w', encoding='utf-8') as f:
        json.dump(relatorio, f, indent=2, ensure_ascii=False)

    print(f"\n--- Auditoria Concluída ---")
    print(f"Perguntas cobertas: {cobertura_total_perguntas} de {total_perguntas}")
    print(f"URIs encontradas: {uris_encontradas_no_indice} de {uris_avaliadas}")
    print(f"Relatório salvo em: {arquivo_relatorio}\n")

# Exemplo de execução:
audit_lcquad2_entities('lcquad2-uris-test-data.json', '/mnt/d/wikidata-dump-formatado-2018-12-17.json', 'relatorio_lcquad2_test.json')