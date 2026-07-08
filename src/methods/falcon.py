import json
import requests
from src.common.dbpedia import extrair_uris_dbpedia
from src.pipeline import utils

# ==========================================
# 1. IDENTIDADE DO PIPELINE
# ==========================================
def describe_myself():
    return {
        "nome_pipeline": "Baseline Oficial - Falcon 2.0 API (DBpedia)",
        "detalhes_metodologia": (
            "Este pipeline é um baseline que terceiriza 100% da extração e desambiguação "
            "para a API pública do Falcon 2.0 da TIB Hannover. Configurado com mode=long "
            "e db=1 para retornar entidades e ontologias da DBpedia (alvo do LC-QuAD e QALD-9)."
        ),
        "modelo_llm": "Nenhum (API Externa Falcon 2.0)",
        "api_endpoint": "https://labs.tib.eu/falcon/falcon2/api?mode=long&db=1",
        "top_k": 5 # Você pode alterar ou adicionar &k=5 na URL se quiser limitar
    }

# ==========================================
# 2. CARREGAMENTO (Zero Recursos Locais!)
# ==========================================
def carregar_recursos():
    config = describe_myself()
    print("☁️ Modo API Externa: Nenhum modelo local ou índice FAISS/BM25 precisa ser carregado.")
    # Retornamos apenas o básico para manter o contrato com o seu utils
    return {
        "arquivo_log_atual": "log_falcon_baseline.jsonl",
        "config": config
    }

# ==========================================
# 3. LÓGICA ESTRATÉGICA (Chamada HTTP)
# ==========================================
def executar_pipeline(pergunta, recursos):
    config = describe_myself()
    url = config["api_endpoint"]
    
    headers = {
        "Content-Type": "application/json"
    }
    
    payload = {
        "text": pergunta
    }
    
    uris_finais = []
    resposta_bruta_api = {}
    
    try:
        # Faz a chamada POST para o Falcon 2.0
        response = requests.post(url, headers=headers, json=payload, timeout=15)
        
        if response.status_code == 200:
            resposta_bruta_api = response.json()
            
            # O Falcon 2.0 retorna chaves como 'entities_dbpedia' e 'relations_dbpedia'.
            # Para garantir robustez máxima contra qualquer variação do JSON deles,
            # extraímos todas as URIs da DBpedia que vierem na resposta:
            texto_json = json.dumps(resposta_bruta_api)
            
            uris_finais = extrair_uris_dbpedia(texto_json)
            
        else:
            print(f"⚠️ Erro na API do Falcon: Status {response.status_code} para a pergunta: '{pergunta}'")
            resposta_bruta_api = {"error": f"HTTP {response.status_code}", "body": response.text}
            
    except Exception as e:
        print(f"❌ Falha de conexão com a API do Falcon: {e}")
        resposta_bruta_api = {"error": str(e)}

    # --- LOG QUALITATIVO ---
    log_item = {
        "pergunta": pergunta,
        "etapa_1_extracao": {
            "prompt_enviado": "N/A (API Externa)", 
            "resposta_bruta_llm": "N/A", 
            "entidades_geradas": []
        },
        "etapa_2_faiss": {
            "lista_candidatos_recuperados": [], 
            "dicionario_contexto_corte": {}
        },
        "etapa_3_filtragem": {
            "prompt_enviado": f"POST {url} | Payload: {json.dumps(payload)}", 
            "resposta_bruta_llm": json.dumps(resposta_bruta_api, ensure_ascii=False), 
            "uris_finais": uris_finais
        }
    }
    
    arquivo_log_seguro = recursos.get("arquivo_log_atual", "log_falcon_fallback.jsonl")
    utils.salvar_log_qualitativo(arquivo_log_seguro, log_item)

    return uris_finais

# ==========================================
# TESTE RÁPIDO DO SCRIPT
# ==========================================
if __name__ == "__main__":
    recursos = carregar_recursos()
    pergunta_teste = "Who is the wife of Barack Obama and who painted The Storm on the Sea of Galilee?"
    
    print(f"\n🚀 Testando pergunta: '{pergunta_teste}'...")
    resultado = executar_pipeline(pergunta_teste, recursos)
    
    print("\n✅ URIs Retornadas pelo Falcon 2.0:")
    for uri in resultado:
        print(f"  -> {uri}")
