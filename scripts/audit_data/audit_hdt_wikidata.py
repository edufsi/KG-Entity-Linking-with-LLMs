import json
import argparse
from hdt import HDTDocument

def check_uri_in_hdt(documento_hdt, uri):
    """Verifica se a URI existe como sujeito, objeto ou predicado de forma O(1)."""
    padroes = [
        (uri, "", ""),  # 1. Checa como sujeito
        ("", "", uri),  # 2. Checa como objeto
        ("", uri, "")   # 3. Checa como predicado
    ]
    
    for s, p, o in padroes:
        triplas, cardinalidade = documento_hdt.search_triples(s, p, o)
        if cardinalidade > 0:
            return True
        if next(triplas, None) is not None:
            return True
            
    return False

def encurtar_uri_wikidata(uri_completa):
    """Converte a URI completa do JSON do LC-QuAD 2.0 para o prefixo usado nos nossos índices."""
    return uri_completa.replace("http://www.wikidata.org/prop/direct/", "wdt:") \
                       .replace("http://www.wikidata.org/prop/statement/", "ps:") \
                       .replace("http://www.wikidata.org/prop/qualifier/", "pq:") \
                       .replace("http://www.wikidata.org/prop/", "p:") \
                       .replace("http://www.wikidata.org/entity/", "wd:")

def main():
    parser = argparse.ArgumentParser(description="Audita a cobertura do pipeline usando arquivo HDT offline (Wikidata/LC-QuAD 2.0).")
    parser.add_argument("--benchmark", required=True, help="Caminho para o JSON do benchmark (ex: lcquad2_test.json)")
    parser.add_argument("--prefix", required=True, help="Prefixo dos índices gerados (ex: data/indexes/wikidata_2024)")
    parser.add_argument("--hdt", required=True, help="Caminho para o arquivo bruto .hdt da Wikidata")
    parser.add_argument("--output", default="relatorio_auditoria_wikidata.json", help="Onde salvar o relatório final")
    args = parser.parse_args()
    
    print(f"📂 Carregando arquivo HDT ({args.hdt})... Isso pode levar um minuto para a Wikidata!")
    hdt_doc = HDTDocument(args.hdt)

    print("Carregou!")
    caminho_entidades = f"{args.prefix}_entities.json"
    caminho_relacoes = f"{args.prefix}_relations.json"
    
    # ==============================================================
    # SOLUÇÃO OOM-SAFE: Extrair chaves como Texto (Streaming)
    # ==============================================================
    todas_extraidas = set()
    
    print("⏳ Lendo chaves do JSON de Entidades (Streaming de texto puro)...")
    with open(caminho_entidades, 'r', encoding='utf-8') as f:
        for linha in f:
            linha = linha.strip()
            # O formato salvo foi: "wd:Q123": {"name"...
            if linha.startswith('"wd:') or linha.startswith('"wdt:'):
                chave = linha.split('"')[1]
                todas_extraidas.add(chave)
                
    print("⏳ Lendo chaves do JSON de Relações (Streaming de texto puro)...")
    with open(caminho_relacoes, 'r', encoding='utf-8') as f:
        for linha in f:
            linha = linha.strip()
            if linha.startswith('"wd:') or linha.startswith('"wdt:'):
                chave = linha.split('"')[1]
                todas_extraidas.add(chave)
        
    print(f"✅ {len(todas_extraidas)} URIs curtas (Q-nodes e P-nodes) mantidas na RAM com sucesso.")
    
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
    
    print("\n🔍 Executando auditoria via HDT Wikidata...")

    for idx, item in enumerate(dataset):
        id_pergunta = item.get("id", str(idx))
        
        # Junta entidades e propriedades que o LC-QuAD 2.0 separou no JSON
        target_uris = item.get("target_entities", []) + item.get("target_properties", [])
        
        pergunta_completa = True
        
        for uri_completa in target_uris:
            # Ignora nós em branco ou URIs corrompidas, se houver
            if not uri_completa or not uri_completa.startswith("http"):
                continue
                
            stats["uris_avaliadas"] += 1
            
            uri_curta = encurtar_uri_wikidata(uri_completa)
            
            if uri_curta in todas_extraidas:
                stats["uris_encontradas_no_indice"] += 1
            else:
                pergunta_completa = False
                existe_no_hdt = check_uri_in_hdt(hdt_doc, uri_completa)
                
                reg = {"id": id_pergunta, "uri": uri_curta, "question": item.get("question", "")}
                
                if existe_no_hdt:
                    stats["falha_extracao (existe no HDT)"].append(reg)
                    print(f"⚠️ [QID {id_pergunta}] Falha de Extração: {uri_curta} existe no HDT mas não foi pro JSON.")
                else:
                    stats["falha_base (nao existe no HDT)"].append(reg)
                    print(f"❌ [QID {id_pergunta}] Alvo Fantasma: {uri_curta} NÃO existe no arquivo HDT fornecido.")
                    
        if pergunta_completa:
            stats["cobertura_total_perguntas"] += 1

    print("\n=======================================================")
    print("📊 RELATÓRIO DE AUDITORIA DE COBERTURA WIKIDATA (HDT)")
    print("=======================================================")
    print(f"Perguntas 100% Cobertas: {stats['cobertura_total_perguntas']} / {stats['total_perguntas']}")
    print(f"Taxa de Sucesso por URI: {round((stats['uris_encontradas_no_indice']/stats['uris_avaliadas'])*100, 2) if stats['uris_avaliadas'] > 0 else 0}%")
    print(f"URIs que deveriam ter sido extraídas (Falhas Nossas): {len(stats['falha_extracao (existe no HDT)'])}")
    print(f"URIs inexistentes na base (Fantasmas do Dataset): {len(stats['falha_base (nao existe no HDT)'])}")
    
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
        
    print(f"💾 Relatório salvo em '{args.output}'.")

if __name__ == "__main__":
    main()


"""
python scripts/audit_data/audit_hdt_wikidata.py --benchmark data/raw/lcquad2-uris-test-data.json --prefix /mnt/e/data/indexes/wikidata-2019/wikidata_2019 --hdt /mnt/e/data/indexes/wikidata-2019/latest-all-19-Jun-2019.hdt --output relatorio_auditoria_wikidata.json
"""