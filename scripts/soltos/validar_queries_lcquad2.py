import json
import requests
import time
from tqdm import tqdm

ARQUIVO_LCQUAD = "datasets/lcquad2/test_lcquad2.json" # Altere para o seu arquivo
ATRASO_REQUISICAO = 0.5 # Meio segundo é seguro com o LIMIT 1

HEADERS = {
    'User-Agent': 'LCQuad2_TesterBot/1.0 (mailto:seu_email@dominio.com)',
    'Accept': 'application/sparql-results+json'
}

URL_ENDPOINT = "https://query.wikidata.org/sparql"

PREFIXOS_PADRAO = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX ps: <http://www.wikidata.org/prop/statement/>
PREFIX pq: <http://www.wikidata.org/prop/qualifier/>
"""

def testar_com_limit_1(caminho_json, limite_amostra=50):
    with open(caminho_json, 'r', encoding='utf-8') as f:
        dataset = json.load(f)[:limite_amostra]

    sucessos = 0
    vazios = 0
    erros = 0

    print(f"🚀 Testando {len(dataset)} queries com 'LIMIT 1' na Wikidata...\n")
    
    for item in tqdm(dataset, desc="Validando"):
        query_original = item.get('sparql_wikidata', '').strip()
        if not query_original:
            continue
            
        # Truque: Se a query já tiver 'LIMIT', removemos ou ignoramos, 
        # mas no LC-QuAD geralmente não tem. Apenas injetamos no final.
        query_modificada = query_original
        if "LIMIT" not in query_modificada.upper():
            query_modificada += " LIMIT 1"
            
        query_completa = PREFIXOS_PADRAO + "\n" + query_modificada
        
        try:
            resposta = requests.get(
                URL_ENDPOINT, 
                params={'query': query_completa}, 
                headers=HEADERS,
                timeout=10
            )
            
            if resposta.status_code == 200:
                bindings = resposta.json().get('results', {}).get('bindings', [])
                if len(bindings) > 0:
                    sucessos += 1
                else:
                    print(f"   ⚠️ Query retornou vazio (drift estrutural): {query_modificada[:100]}...")
                    vazios += 1
            else:

                print(resposta.text)
                erros += 1
        except:
            print(f"   ❌ Erro ao executar a query: {query_modificada[:100]}... (verifique a conexão ou o endpoint)")
            erros += 1
            
        time.sleep(ATRASO_REQUISICAO)

    print("\n" + "="*45)
    print(f"✅ Responderam pelo menos 1 item: {sucessos}")
    print(f"🪹 Retornaram Vazio (Drift estrutural): {vazios}")
    print(f"❌ Erros de conexão/sintaxe: {erros}")
    print("="*45)

testar_com_limit_1(ARQUIVO_LCQUAD, limite_amostra=50)