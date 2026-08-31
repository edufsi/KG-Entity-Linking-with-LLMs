import json
import argparse
from hdt import HDTDocument

def check_uri_in_hdt(documento_hdt, uri):
    """Verifica se a URI existe como sujeito, objeto ou predicado de forma O(1)."""
    
    # Vamos iterar sobre os 3 padrões de busca (Sujeito, Objeto, Predicado)
    padroes = [
        (uri, "", ""),  # 1. Checa como sujeito
        ("", "", uri),  # 2. Checa como objeto
        ("", uri, "")   # 3. Checa como predicado
    ]
    
    for s, p, o in padroes:
        triplas, cardinalidade = documento_hdt.search_triples(s, p, o)
        
        # Se o índice do HDT já sabe que tem mais de 0, retorna instantaneamente
        if cardinalidade > 0:
            return True
            
        # Fallback de segurança (caso o índice de cardinalidade falhe, tentamos pegar APENAS o 1º elemento)
        if next(triplas, None) is not None:
            return True
            
    return False

def main():
    parser = argparse.ArgumentParser(description="Audita a cobertura do pipeline usando arquivo HDT offline.")
    parser.add_argument("--benchmark", required=True, help="Caminho para o JSON do benchmark (ex: qald9.json)")
    parser.add_argument("--prefix", required=True, help="Prefixo dos índices gerados (ex: data/indexes/dbpedia_2016_04)")
    parser.add_argument("--hdt", required=True, help="Caminho para o arquivo bruto .hdt")
    parser.add_argument("--output", default="relatorio_auditoria_hdt.json", help="Onde salvar o relatório final")
    args = parser.parse_args()
    
    print(f"📂 Carregando arquivo HDT ({args.hdt})...")
    hdt_doc = HDTDocument(args.hdt)
    
    caminho_entidades = f"{args.prefix}_entities.json"
    caminho_relacoes = f"{args.prefix}_relations.json"
    
    with open(caminho_entidades, 'r', encoding='utf-8') as f:
        todas_extraidas = set(json.load(f).keys())
    with open(caminho_relacoes, 'r', encoding='utf-8') as f:
        todas_extraidas = todas_extraidas.union(set(json.load(f).keys()))
        
    print(f"✅ {len(todas_extraidas)} URIs carregadas dos índices JSON.")
    
    with open(args.benchmark, 'r', encoding='utf-8') as f:
        dataset = json.load(f)

    stats = {
        "total_perguntas": len(dataset),
        "cobertura_total_perguntas": 0,
        "uris_avaliadas": 0,
        "uris_encontradas_no_indice": 0,
        "falha_extracao (existe no HDT)": [],
        "falha_base (nao existe no HDT)": []
    }
    
    print("\n🔍 Executando auditoria via HDT...")

    dataset = dataset if isinstance(dataset, list) else dataset.get("questions", [])

    for idx, item in enumerate(dataset):
        print(item)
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
                stats["uris_encontradas_no_indice"] += 1
            else:
                pergunta_completa = False
                existe_no_hdt = check_uri_in_hdt(hdt_doc, uri_completa)
                
                reg = {"id": id_pergunta, "uri": uri_curta, "question": item.get("question", "")}
                
                if existe_no_hdt:
                    stats["falha_extracao (existe no HDT)"].append(reg)
                    print(f"⚠️ [QID {id_pergunta}] Falha de Extração: {uri_curta}")
                else:
                    stats["falha_base (nao existe no HDT)"].append(reg)
                    print(f"❌ [QID {id_pergunta}] Alvo Fantasma: {uri_curta}")
                    
        if pergunta_completa:
            stats["cobertura_total_perguntas"] += 1

    print("\n=======================================================")
    print("📊 RELATÓRIO DE AUDITORIA DE COBERTURA (HDT)")
    print("=======================================================")
    print(f"Perguntas 100% Cobertas: {stats['cobertura_total_perguntas']} / {stats['total_perguntas']}")
    print(f"Taxa de Sucesso por URI: {round((stats['uris_encontradas_no_indice']/stats['uris_avaliadas'])*100, 2) if stats['uris_avaliadas'] > 0 else 0}%")
    print(f"URIs que deveriam ter sido extraídas: {len(stats['falha_extracao (existe no HDT)'])}")
    print(f"URIs inexistentes na base: {len(stats['falha_base (nao existe no HDT)'])}")
    
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
        
    print(f"💾 Relatório salvo em '{args.output}'.")

if __name__ == "__main__":
    main()

# TREINO
"""
python3 scripts/audit_data/audit_hdt.py --benchmark qald-9-train.json --prefix /mnt/d/data/indexes/2016-10/dbpedia_2016_10_hdt --hdt /mnt/d/dbpedia2016-10.hdt --output relatorio_hdt_qald9_train.json
"""

# TESTE
"""
python3 scripts/audit_data/audit_hdt.py --benchmark data/raw/qald-9-test.json --prefix /mnt/e/data/indexes/2016-10/dbpedia_2016_10_hdt --hdt /mnt/e/dbpedia2016-10/dbpedia2016-10.hdt --output relatorio_hdt_qald9_test.json
"""