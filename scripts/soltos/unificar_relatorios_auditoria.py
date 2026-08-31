import json
import os

def unificar_relatorios(caminho_relatorio1, caminho_relatorio2, caminho_saida):
    print(f"Lendo relatórios: {caminho_relatorio1} e {caminho_relatorio2}")
    
    with open(caminho_relatorio1, 'r', encoding='utf-8') as f:
        r1 = json.load(f)
    with open(caminho_relatorio2, 'r', encoding='utf-8') as f:
        r2 = json.load(f)

    # Função auxiliar para pegar chaves que podem ter nomes diferentes entre os arquivos
    def get_val(d, *chaves):
        for c in chaves:
            if c in d:
                return d[c]
        return 0

    # Soma as métricas gerais
    total_perguntas = get_val(r1, "total_perguntas", "perguntas_totais") + get_val(r2, "total_perguntas", "perguntas_totais")
    cobertura_total = get_val(r1, "cobertura_total_perguntas", "perguntas_100_porcento") + get_val(r2, "cobertura_total_perguntas", "perguntas_100_porcento")
    uris_avaliadas = get_val(r1, "uris_avaliadas") + get_val(r2, "uris_avaliadas")
    uris_ok = get_val(r1, "uris_encontradas_no_indice", "uris_ok") + get_val(r2, "uris_encontradas_no_indice", "uris_ok")

    # Unifica as listas de falhas garantindo que não haja URIs repetidas (usando um set de controle por URI)
    uris_vistas = set()
    falhas_combinadas = []

    # Coleta todas as chaves possíveis de listas de falha dos dois relatórios
    chaves_falha = [
        "falha_extracao (existe no HDT)", 
        "falha_base (nao existe no HDT)", 
        "falha_extracao (existe no grafo)", 
        "falha_dataset (nao existe no grafo)",
        "falha_extracao",
        "falha_base"
    ]

    for rel in [r1, r2]:
        for chave in chaves_falha:
            if chave in rel:
                for item in rel[chave]:
                    # Padroniza as chaves internas do dicionário de falha (pergunta_id vs id, pergunta vs question)
                    uid = item.get("id") or item.get("pergunta_id")
                    uri = item.get("uri")
                    questao = item.get("question") or item.get("pergunta")

                    # Identificador único para evitar duplicata (mesma URI falhando)
                    if uri and uri not in uris_vistas:
                        uris_vistas.add(uri)
                        falhas_combinadas.append({
                            "id": str(uid),
                            "uri": uri,
                            "question": questao
                        })

    # Monta o relatório unificado padronizado
    relatorio_unificado = {
        "total_perguntas": total_perguntas,
        "cobertura_total_perguntas": cobertura_total,
        "uris_avaliadas": uris_avaliadas,
        "uris_encontradas_no_indice": uris_ok,
        "falhas_para_resgatar": falhas_combinadas
    }

    with open(caminho_saida, 'w', encoding='utf-8') as f:
        json.dump(relatorio_unificado, f, indent=2, ensure_ascii=False)

    print(f"\nUnificação concluída com sucesso!")
    print(f"Total de perguntas unificadas: {total_perguntas}")
    print(f"Total de URIs únicas para resgate reunidas: {len(falhas_combinadas)}")
    print(f"Salvo em: {caminho_saida}")

# Exemplo de uso:
unificar_relatorios('relatorio_sparql_lcquad_test.json', 'relatorio_sparql_lcquad_test.json', 'relatorio_sparql_lcquad_unificado.json')