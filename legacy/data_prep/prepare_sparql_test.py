import json
import re
import ollama
from tqdm import tqdm
import argparse


# =====================================================================
# 1. PROMPT FEW-SHOT (TEMPLATE)
# =====================================================================
PROMPT_SYSTEM = """You are an expert SPARQL developer. Your ONLY task is to translate an English question into a valid SPARQL query for DBpedia.

RULES:
1. NEVER write introductory text, explanations, or markdown code blocks.
2. ONLY output the raw SPARQL query.
3. Use '?ans' or '?uri' as the variable for the final answer.
4. Use '?var1', '?var2', or '?x' for intermediate variables.

EXAMPLES:

Input: translate question to SPARQL: What is the region of Tom Perriello ? | Entities possibly involved: dbr:Tom_Perriello
Output: SELECT DISTINCT ?uri WHERE { dbr:Tom_Perriello dbo:region ?uri . }

Input: translate question to SPARQL: In which part of the world can i find Xynisteri and Mavro? | Entities possibly involved: dbr:Xynisteri, dbr:Mavro
Output: SELECT DISTINCT ?uri WHERE { dbr:Mavro dbo:origin ?uri . dbr:Xynisteri dbo:origin ?uri . }

Input: translate question to SPARQL: What awards did the film director of The Haunted House win ? | Entities possibly involved: dbr:The_Haunted_House_(1929_film)
Output: SELECT DISTINCT ?uri WHERE { ?x dbo:award ?uri . dbr:The_Haunted_House_\(1929_film\) dbo:director ?x . }

Input: translate question to SPARQL: How many people live in Wilton, Connecticut? | Entities possibly involved: dbr:Wilton,_Connecticut
Output: SELECT (COUNT(?uri) AS ?count) WHERE { ?uri dbp:residence dbr:Wilton,_Connecticut . }

Input: translate question to SPARQL: Is Peter Piper Pizza in the pizza industry? | Entities possibly involved: dbr:Peter_Piper_Pizza, dbr:Pizza
Output: ASK WHERE { dbr:Peter_Piper_Pizza dbo:industry dbr:Pizza }
"""

# =====================================================================
# 2. FUNÇÕES DE PRÉ E PÓS-PROCESSAMENTO
# =====================================================================
def limpar_sparql_target(query):
    """Converte URIs completas do gabarito em prefixos de forma limpa."""
    if not query: return ""
    # Removi qualquer artefato de markdown, usando apenas a string pura
    q = query.replace("<http://dbpedia.org/resource/", "dbr:")
    q = q.replace("<http://dbpedia.org/ontology/", "dbo:")
    q = q.replace("<http://dbpedia.org/property/", "dbp:")
    q = q.replace("<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>", "rdf:type")
    q = q.replace(">", "")
    return " ".join(q.split())

def extrair_entidades(query_limpa):
    """Extrai os 'dbr:' do gabarito garantindo que não puxa pontos finais do SPARQL."""
    # Captura dbr: seguido de qualquer coisa que NÃO seja espaço, chave ou ponto.
    raw_entities = re.findall(r'dbr:[^\s\{\}]+', query_limpa)
    
    entidades_limpas = set()
    for e in raw_entities:
        # Garante que removemos o ponto final ('.') ou ponto e vírgula (';') 
        # caso eles estejam colados no final da entidade
        entidades_limpas.add(e.rstrip('.;'))
        
    return ", ".join(list(entidades_limpas))

def limpar_saida_llm(texto):
    """
    Remove blocos de código markdown e textos introdutórios que o LLM gera.
    """
    # Forma segura de buscar as crases sem quebrar o interpretador do chat
    marcador = "`" * 3
    pattern_md = marcador + r'(?:sparql)?(.*?)' + marcador
    
    # Procura pelo bloco markdown
    match_md = re.search(pattern_md, texto, re.DOTALL | re.IGNORECASE)
    if match_md:
        texto = match_md.group(1)
        
    # Força a captura apenas a partir dos comandos principais do SPARQL
    match_query = re.search(r'(SELECT|ASK|COUNT)\s.*', texto, re.DOTALL | re.IGNORECASE)
    if match_query:
        texto = match_query.group(0)
        
    return " ".join(texto.replace('\n', ' ').split()).strip()

# =====================================================================
# 3. MOTOR DE INFERÊNCIA PRINCIPAL
# =====================================================================
def executar_inferencia(arquivo_entrada, arquivo_saida, modelo="llama3.1"):
    print(f"📖 Carregando dataset: {arquivo_entrada}")
    with open(arquivo_entrada, 'r', encoding='utf-8') as f:
        dados = json.load(f)
        
    resultados = []
    
    print(f"🤖 Iniciando inferência com '{modelo}'...")
    
    for item in tqdm(dados, desc="Gerando Queries"):
        pergunta = item.get('corrected_question', '')
        gabarito_bruto = item.get('sparql_query', '')
        
        # 1. Limpa o gabarito e extrai entidades dinamicamente para o prompt
        gabarito_limpo = limpar_sparql_target(gabarito_bruto)
        entidades = extrair_entidades(gabarito_limpo)
        
        prompt_input = f"translate question to SPARQL: {pergunta} | Entities possibly involved: {entidades}"
        mensagem_usuario = f"NOW PARSE THIS INPUT:\n{prompt_input}\nOutput:"
        
        try:
            # 2. Chama a API do Ollama
            resposta = ollama.chat(
                model=modelo,
                messages=[
                    {'role': 'system', 'content': PROMPT_SYSTEM},
                    {'role': 'user', 'content': mensagem_usuario}
                ],
                options={'temperature': 0.0} 
            )
            
            saida_bruta = resposta['message']['content']
            saida_limpa = limpar_saida_llm(saida_bruta)
            
        except Exception as e:
            print(f"\n⚠️ Erro na predição do ID {item.get('_id', 'N/A')}: {e}")
            saida_limpa = ""
            
        # 3. Guarda o resultado no formato esperado pelo Avaliador
        resultados.append({
            "id": item.get('_id', len(resultados)),
            "input_prompt": prompt_input,
            "target_sparql": gabarito_limpo, # Passa o limpo para facilitar a avaliação
            "prediction": saida_limpa
        })
        
        # Salva o progresso a cada 20 perguntas
        if len(resultados) % 20 == 0:
            with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
                json.dump(resultados, f_out, ensure_ascii=False, indent=4)

    # Salvamento Final
    with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
        json.dump(resultados, f_out, ensure_ascii=False, indent=4)
        
    print(f"\n✅ Concluído! {len(resultados)} queries geradas e salvas em '{arquivo_saida}'.")

# =====================================================================
# INICIALIZAÇÃO VIA TERMINAL
# =====================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Executa o LLaMA via Ollama para gerar SPARQL.")
    parser.add_argument("--entrada", type=str, required=True, help="Caminho do JSON original do LC-QuAD")
    parser.add_argument("--saida", type=str, required=True, help="Caminho para salvar os resultados")
    parser.add_argument("--modelo", type=str, default="llama3.1", help="Nome do modelo no Ollama")
    
    args = parser.parse_args()
    executar_inferencia(args.entrada, args.saida, args.modelo)