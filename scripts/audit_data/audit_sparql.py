import json
import urllib.parse
import urllib.request
import argparse

def check_uri_in_virtuoso(endpoint_url, uri):
    """Verifica de forma ultrarrápida (ASK query) se a URI existe no grafo do Virtuoso."""
    query = f"ASK {{ {{ <{uri}> ?p ?o }} UNION {{ ?s <{uri}> ?o }} UNION {{ ?s ?p <{uri}> }} }}"
    params = urllib.parse.urlencode({'query': query, 'format': 'application/json'}).encode('utf-8')
    req = urllib.request.Request(endpoint_url, data=params, headers={'Accept': 'application/json'})
    
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res = json.loads(response.read().decode('utf-8'))
            return res.get('boolean', False)
    except Exception:
        return False

def main():
    parser = argparse.ArgumentParser(description="Audita a cobertura do pipeline usando endpoint SPARQL.")
    parser.add_argument("--benchmark", required=True, help="Caminho para o JSON do benchmark (ex: lcquad.json)")
    parser.add_argument("--prefix", required=True, help="Prefixo dos índices gerados (ex: data/indexes/dbpedia_2016_04_virtuoso)")
    parser.add_argument("--endpoint", default="http://localhost:8890/sparql", help="URL do endpoint SPARQL")
    parser.add_argument("--output", default="relatorio_auditoria_sparql.json", help="Onde salvar o relatório final")
    args = parser.parse_args()
    
    caminho_entidades = f"{args.prefix}_entities.json"
    caminho_relacoes = f"{args.prefix}_relations.json"
    
    print(f"📂 Carregando índices de {args.prefix} para a memória RAM...")
    with open(caminho_entidades, 'r', encoding='utf-8') as f:
        entidades_extraidas = set(json.load(f).keys())
    with open(caminho_relacoes, 'r', encoding='utf-8') as f:
        relacoes_extraidas = set(json.load(f).keys())
        
    todas_extraidas = entidades_extraidas.union(relacoes_extraidas)
    print(f"✅ Prontos: {len(entidades_extraidas)} entidades e {len(relacoes_extraidas)} relações no índice.")
    
    with open(args.benchmark, 'r', encoding='utf-8') as f:
        dataset = json.load(f)

    stats = {
        "perguntas_totais": len(dataset),
        "perguntas_100_porcento": 0,
        "uris_avaliadas": 0,
        "uris_ok": 0,
        "falha_extracao (existe no grafo)": [],
        "falha_dataset (nao existe no grafo)": []
    }
    
    print(f"\n🔍 Iniciando verificação contra o endpoint: {args.endpoint}")
    for idx, item in enumerate(dataset):
        id_pergunta = item.get("id", str(idx))
        target_uris = item.get("target_uris", [])
        
        pergunta_completa = True
        
        for uri_completa in target_uris:
            if uri_completa in ["http://www.w3.org/1999/02/22-rdf-syntax-ns#type", "a"]:
                continue
                
            stats["uris_avaliadas"] += 1
            
            uri_curta = uri_completa.replace("http://dbpedia.org/resource/", "dbr:") \
                                    .replace("http://dbpedia.org/ontology/", "dbo:") \
                                    .replace("http://dbpedia.org/property/", "dbp:")
            
            if uri_curta in todas_extraidas:
                print(f"✅ [QID {id_pergunta}] URI encontrada no índice: {uri_curta}")
                stats["uris_ok"] += 1
            else:
                pergunta_completa = False
                existe_no_grafo = check_uri_in_virtuoso(args.endpoint, uri_completa)
                
                info_falha = {
                    "pergunta_id": id_pergunta,
                    "uri": uri_curta,
                    "pergunta": item.get("question", "")
                }
                
                if existe_no_grafo:
                    stats["falha_extracao (existe no grafo)"].append(info_falha)
                    print(f"⚠️ [QID {id_pergunta}] Falha de Extração: {uri_curta} existe na DBpedia, mas faltou no JSON!")
                else:
                    stats["falha_dataset (nao existe no grafo)"].append(info_falha)
                    print(f"❌ [QID {id_pergunta}] Alvo Fantasma: {uri_curta} não existe no grafo original!")
                    
        if pergunta_completa:
            stats["perguntas_100_porcento"] += 1
            
    print("\n=======================================================")
    print("📊 RELATÓRIO DE AUDITORIA DE COBERTURA (SPARQL)")
    print("=======================================================")
    print(f"Total de Perguntas Avaliadas: {stats['perguntas_totais']}")
    print(f"Perguntas com 100% de cobertura: {stats['perguntas_100_porcento']} ({round((stats['perguntas_100_porcento']/stats['perguntas_totais'])*100, 1)}%)")
    print(f"Total de URIs Alvo Avaliadas: {stats['uris_avaliadas']}")
    print(f"URIs cobertores no Índice: {stats['uris_ok']} ({round((stats['uris_ok']/stats['uris_avaliadas'])*100, 1) if stats['uris_avaliadas'] > 0 else 0}%)")
    print(f"URIs perdidas pelo extrator (Para consertar): {len(stats['falha_extracao (existe no grafo)'])}")
    print(f"URIs mortas/fantasmas na DBpedia: {len(stats['falha_dataset (nao existe no grafo)'])}")
    
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(f"💾 Relatório salvo em '{args.output}'.")

if __name__ == "__main__":
    main()


# TESTE
"""
python3 scripts/audit_data/audit_sparql.py --benchmark lcquad-uris-test-data.json --prefix /mnt/d/data/indexes/2016-04/dbpedia_2016_04_virtuoso --endpoint http://localhost:8890/sparql --output relatorio_sparql_lcquad_test.json
"""

# TREINO
"""
python3 scripts/audit_data/audit_sparql.py --benchmark lcquad-uris-train-data.json --prefix /mnt/d/data/indexes/2016-04/dbpedia_2016_04_virtuoso --endpoint http://localhost:8890/sparql --output relatorio_sparql_lcquad_train.json
"""