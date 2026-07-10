import argparse
import json
import re
import os
from datetime import datetime
from rdflib import Graph
from rdflib_hdt import HDTStore, HDTDocument
import concurrent.futures
from tqdm import tqdm
import signal

# =====================================================================
# SISTEMA DE TIMEOUT (ALARM DO LINUX)
# =====================================================================
class TimeoutException(Exception):
    pass

def timeout_handler(signum, frame):
    """Esta função é chamada pelo Sistema Operacional quando o tempo acaba"""
    raise TimeoutException("Timeout atingido!")

signal.signal(signal.SIGALRM, timeout_handler)

def executar_query_segura(grafo, query, timeout=5):
    """Usa interrupção de hardware para fuzilar queries infinitas."""
    signal.alarm(timeout)
    
    try:
        resultado = grafo.query(query)
        signal.alarm(0)
        return extrair_resultados_execucao(resultado)
        
    except TimeoutException:
        raise TimeoutError(f"Timeout: A query foi abortada pelo SO após {timeout} segundos.")
        
    except Exception as e:
        signal.alarm(0)
        raise e
        
    finally:
        signal.alarm(0)

def query_tem_padrao_suicida(query):
    """
    Função mantida como 'placeholder' caso você descubra no futuro 
    outra palavra-chave bizarra que queira bloquear instantaneamente.
    O bloqueio de FILTER foi removido pois o Timeout já cobre esse risco.
    """
    return None

def avaliar_execucao(sparql_gt, sparql_pred, grafo_sparql):
    """Roda ambas as queries no HDT com limite de tempo e bloqueio de queries tóxicas."""
    query_gt_full = PREFIXOS + "\n" + limpar_query_e_consertar_sintaxe(sparql_gt)
    query_pred_full = PREFIXOS + "\n" + limpar_query_e_consertar_sintaxe(sparql_pred)
    
    # 1. Executa Gabarito (GT)
    try:
        set_gt = executar_query_segura(grafo_sparql, query_gt_full, timeout=5)
    except Exception as e:
        set_gt = set([f"ERRO_SINTAXE_GT: {str(e)}"])

    # 2. Avaliação Pré-Voo do Modelo (Predição)
    motivo_bloqueio = query_tem_padrao_suicida(query_pred_full)
    
    if motivo_bloqueio:
        set_pred = set([f"ERRO_SINTAXE_PRED: {motivo_bloqueio}"])
    else:
        try:
            set_pred = executar_query_segura(grafo_sparql, query_pred_full, timeout=5)
        # Pegamos explicitamente o erro de Timeout que criamos
        except TimeoutError as te:
            set_pred = set([f"ERRO_SINTAXE_PRED: {str(te)}"])
        except Exception as e:
            set_pred = set([f"ERRO_SINTAXE_PRED: {str(e)}"])
        
    # 3. Compara os resultados
    if any(isinstance(item, str) and item.startswith("ERRO_SINTAXE") for item in set_gt) or \
       any(isinstance(item, str) and item.startswith("ERRO_SINTAXE") for item in set_pred):
        return False, set_gt, set_pred
        
    is_execution_match = (set_gt == set_pred)
    return is_execution_match, set_gt, set_pred

# =====================================================================
# INICIALIZAÇÃO DO MOTOR SPARQL
# =====================================================================
print("📦 Carregando o grafo HDT da DBpedia...")
try:
    store = HDTStore("data/dbpedia/dbpedia2016-10/dbpedia2016-10.hdt")
    grafo_sparql = Graph(store=store)
    print("✅ Grafo HDT carregado com sucesso na memória!")
except Exception as e:
    print(f"❌ Erro crítico ao carregar o HDT: {e}")
    exit(1)

PREFIXOS = """
PREFIX dbr: <http://dbpedia.org/resource/>
PREFIX dbo: <http://dbpedia.org/ontology/>
PREFIX dbp: <http://dbpedia.org/property/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""

def extrair_resultados_execucao(resultado_rdflib):
    if resultado_rdflib.type == 'ASK':
        return {str(resultado_rdflib.askAnswer)}
    elif resultado_rdflib.type == 'SELECT':
        res_set = set()
        for row in resultado_rdflib:
            res_set.add(tuple(str(item) for item in row))
        return res_set
    return set()

def limpar_query_e_consertar_sintaxe(query):
    if not query: return ""
    match = re.search(r'(?i)(SELECT|ASK)\s+.*', query, re.DOTALL)
    q = match.group(0) if match else query
    q = re.sub(r'(?i)SELECT\s+DISTINCT\s+COUNT\(\s*(\?[a-zA-Z0-9_]+)\s*\)', r'SELECT (COUNT(DISTINCT \1) AS ?count)', q)
    q = re.sub(r'(?i)SELECT\s+COUNT\(\s*(\?[a-zA-Z0-9_]+)\s*\)', r'SELECT (COUNT(\1) AS ?count)', q)
    return q

# =====================================================================
# 1. FUNÇÕES DE NORMALIZAÇÃO E EXTRAÇÃO SPARQL
# =====================================================================
def normalizar_uris_sparql(query):
    if not query: return ""
    q = query.replace("<http://dbpedia.org/resource/", "dbr:")
    q = q.replace("<http://dbpedia.org/ontology/", "dbo:")
    q = q.replace("<http://dbpedia.org/property/", "dbp:")
    q = q.replace("<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>", "rdf:type")
    q = q.replace(">", "")
    return " ".join(q.split())

def extrair_triplas_sparql(query_normalizada, modo_esqueleto=False):
    query = query_normalizada.replace("\n", " ").strip()
    tipo_query = "SELECT"
    if "ASK WHERE" in query: tipo_query = "ASK"
    elif "COUNT(" in query: tipo_query = "COUNT"
        
    bloco_where = re.search(r'WHERE\s*\{(.*?)\}', query, re.IGNORECASE)
    if not bloco_where: return set()
        
    conteudo_where = bloco_where.group(1).strip()
    triplas_brutas = [t.strip() for t in conteudo_where.split('.') if t.strip()]
    
    triplas_processadas = set()
    for tripla in triplas_brutas:
        if tripla.lower().startswith("prefix"): continue
        tripla_modificada = re.sub(r'\?[a-zA-Z0-9_]+', '[VAR]', tripla)
        if modo_esqueleto:
            tripla_modificada = re.sub(r'(dbr:|dbo:|dbp:|rdf:)[^\s]+', '<URI>', tripla_modificada)
        tripla_modificada = " ".join(tripla_modificada.split())
        triplas_processadas.add(f"{tipo_query} -> {tripla_modificada}")
        
    return triplas_processadas

def extrair_todas_uris_sparql(query_normalizada):
    return set(re.findall(r'(dbr:[^\s\.\}]+|dbo:[^\s\.\}]+|dbp:[^\s\.\}]+|rdf:type)', query_normalizada))

# =====================================================================
# 2. FUNÇÕES DE CHECAGEM DE ALUCINAÇÃO NO GRAFO
# =====================================================================
def is_dbo_classe(uri):
    if uri.startswith("dbo:"):
        nome = uri.split(":")[1]
        if nome and nome[0].isupper():
            return True
    return False

def classificar_alucinacao(uri, hdt_doc, vocab_relacoes, dict_entidades=None):
    uri = uri.strip().strip(".,)}") 
    if uri in ["rdf:type", "ASK", "COUNT"]: return None

    is_propriedade = uri.startswith("dbp:") or (uri.startswith("dbo:") and not is_dbo_classe(uri))
    is_entidade_ou_classe = uri.startswith("dbr:") or is_dbo_classe(uri)

    if is_propriedade:
        if vocab_relacoes and uri in vocab_relacoes: return None
        if hdt_doc is not None:
            prefixo_completo = "http://dbpedia.org/ontology/" if uri.startswith("dbo:") else "http://dbpedia.org/property/"
            uri_full = uri.replace("dbo:", prefixo_completo).replace("dbp:", prefixo_completo)
            _, card_relacao = hdt_doc.search_triples("", uri_full, "")
            if card_relacao > 0: return None 
        return "relacao"

    elif is_entidade_ou_classe:
        if dict_entidades is not None and uri in dict_entidades: return None
        if hdt_doc is not None:
            if uri.startswith("dbr:"):
                uri_full = uri.replace("dbr:", "http://dbpedia.org/resource/")
                _, card_suj = hdt_doc.search_triples(uri_full, "", "")
                if card_suj > 0: return None
                _, card_obj = hdt_doc.search_triples("", "", uri_full)
                if card_obj > 0: return None
            elif is_dbo_classe(uri):
                uri_full = uri.replace("dbo:", "http://dbpedia.org/ontology/")
                _, card_classe = hdt_doc.search_triples("", "http://www.w3.org/1999/02/22-rdf-syntax-ns#type", uri_full)
                if card_classe > 0: return None
        return "entidade"

    return "sintaxe"

# =====================================================================
# 3. MOTOR PRINCIPAL DE AVALIAÇÃO SPARQL
# =====================================================================
def avaliar_sparql(arquivo_resultados, arquivo_saida, titulo_relatorio, descricao_modelo, hdt_doc=None, vocab_relacoes=None, dict_entidades=None):
    with open(arquivo_resultados, 'r', encoding='utf-8') as f:
        dados = json.load(f)

    total_precision = total_recall = 0
    total_exemplos = len(dados)
    total_execution_matches = exact_matches = skeleton_matches = 0
    
    total_alucinacoes_relacao = total_alucinacoes_entidade = total_alucinacoes_sintaxe = 0

    log_detalhado = "\n\n==================================================\n"
    log_detalhado += "📋 DETALHAMENTO POR PERGUNTA E CLASSIFICAÇÃO SPARQL\n"
    log_detalhado += "==================================================\n"

    cont = 0

    for item in tqdm(dados, desc="Avaliando SPARQL"):
        cont += 1

        if(cont == 711):
            # ERRO
            teve_erro_sintaxe_fatal = True
            acertos = set()
            precision = 0
            recall = 0
            gt_norm = ""
            pred_norm = ""
            pergunta_texto = item.get('pergunta', 'N/A')
            item_id = item.get('id', 'N/A')
        else:

            print(cont)

            gt_norm = normalizar_uris_sparql(item.get('sparql_esperado', ''))
            pred_norm = normalizar_uris_sparql(item.get('sparql_gemma', ''))
            pergunta_texto = item.get('pergunta', 'N/A')
            item_id = item.get('id', 'N/A')
            
            gt_triplas_exatas = extrair_triplas_sparql(gt_norm, modo_esqueleto=False)
            pred_triplas_exatas = extrair_triplas_sparql(pred_norm, modo_esqueleto=False)
            
            gt_triplas_esq = extrair_triplas_sparql(gt_norm, modo_esqueleto=True)
            pred_triplas_esq = extrair_triplas_sparql(pred_norm, modo_esqueleto=True)

            is_exact = (gt_triplas_exatas == pred_triplas_exatas) and len(gt_triplas_exatas) > 0
            is_skeleton = (gt_triplas_esq == pred_triplas_esq) and len(gt_triplas_esq) > 0

            # Mágica de Execução com a Guilhotina
            match_execucao, resultados_gt, resultados_pred = avaliar_execucao(item.get('sparql_esperado', ''), item.get('sparql_gemma', ''), grafo_sparql)
            
            # A REGRINHA DA GUILHOTINA: Se tem erro sintaxe, é classe 4 IMEDIATAMENTE!
            teve_erro_sintaxe_fatal = any(isinstance(r, str) and r.startswith("ERRO_SINTAXE_PRED") for r in resultados_pred)

            if teve_erro_sintaxe_fatal:
                melhor_classe = "❌ Classe 4: Erro (Falha na estrutura lógica ou geração inválida)"
                
            elif match_execucao:
                total_execution_matches += 1
                if is_exact:
                    exact_matches += 1
                    melhor_classe = "🎯 Classe 1: Exact Match Lógico e de Execução (Perfeito)"
                else:
                    melhor_classe = "🚀 Classe 2: Execution Match (Estrutura diferente, mas retornou a resposta correta!)"
                    
            elif is_exact:
                exact_matches += 1
                melhor_classe = "🧩 Classe 3: Exact Match Lógico (Mas a execução falhou ou retornou dados diferentes)"
                
            elif is_skeleton:
                skeleton_matches += 1
                melhor_classe = "🧩 Classe 3: Skeleton Match (Acertou a lógica do WHERE, mas errou as URIs ou a execução falhou)"
                
            else:
                melhor_classe = "❌ Classe 4: Erro (Falha na estrutura lógica ou geração inválida)"

            # Cálculos de precisão e recall das triplas
            acertos = pred_triplas_exatas.intersection(gt_triplas_exatas)
            precision = len(acertos) / len(pred_triplas_exatas) if len(pred_triplas_exatas) > 0 else 0
            recall = len(acertos) / len(gt_triplas_exatas) if len(gt_triplas_exatas) > 0 else 0
            total_precision += precision
            total_recall += recall

            # Rastreador de Alucinações
            uris_pred = extrair_todas_uris_sparql(pred_norm)
            if vocab_relacoes is not None or hdt_doc is not None:
                for uri in uris_pred:
                    tipo_erro = classificar_alucinacao(uri, hdt_doc, vocab_relacoes, dict_entidades=dict_entidades)
                    if tipo_erro == "relacao": total_alucinacoes_relacao += 1
                    elif tipo_erro == "entidade": total_alucinacoes_entidade += 1
                    elif tipo_erro == "sintaxe": total_alucinacoes_sintaxe += 1

        # Construção do Relatório
        log_detalhado += f"\n🔹 ID: {item_id}\n"
        log_detalhado += f"📝 Pergunta: {pergunta_texto}\n"
        log_detalhado += f"🎯 Esperado (Norm): {gt_norm}\n"
        log_detalhado += f"🤖 Obtido   (Norm): {pred_norm}\n"
        log_detalhado += f"🏆 Diagnóstico: {melhor_classe}\n"
        
        if not match_execucao:
            log_detalhado += f"   ⚠️ Resultados Diferem:\n"
            log_detalhado += f"      -> Output Esperado (BD): {list(resultados_gt)[:5]} {'...' if len(resultados_gt) > 5 else ''}\n"
            log_detalhado += f"      -> Output Obtido   (BD): {list(resultados_pred)[:5]} {'...' if len(resultados_pred) > 5 else ''}\n"
        else:
            log_detalhado += f"   ✅ Resposta do BD: {list(resultados_gt)[:3]}\n"

        log_detalhado += f"   - Triplas GT: {list(gt_triplas_exatas)}\n"
        log_detalhado += f"   - Triplas Pred: {list(pred_triplas_exatas)}\n"
        log_detalhado += "-" * 70

    relatorio_resumo = f"""==================================================
        📊 RELATÓRIO DE MÉTRICAS SPARQL (MÉTODO DE EXECUÇÃO)
==================================================
TÍTULO: {titulo_relatorio}
DATA: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}
--------------------------------------------------
📝 CARACTERÍSTICAS: {descricao_modelo}
--------------------------------------------------
MÉTRICAS ALCANÇADAS (Baseado em {total_exemplos} amostras):

[MÉTRICAS LÓGICAS DE CONSULTA]
🎯 Exact Match Lógico (Ordem/variável agnóstica): {(exact_matches/total_exemplos)*100:.2f}%
🚀 Execution Match (Respostas idênticas no Grafo HDT): {(total_execution_matches/total_exemplos)*100:.2f}%
🧩 Skeleton Match Lógico (Estrutura correta): {(skeleton_matches/total_exemplos)*100:.2f}%

[MÉTRICAS DE COMPONENTES (TRIPLAS DO WHERE)]
✅ Precisão Média (Triplos)         : {total_precision/total_exemplos:.4f}
📈 Recall Médio (Triplos)           : {total_recall/total_exemplos:.4f}

[DIAGNÓSTICO DE ALUCINAÇÕES (Média por pergunta)]
👻 Relações Inventadas (dbo/dbp)    : {total_alucinacoes_relacao/total_exemplos:.4f}
👽 Entidades Fantasmas (dbr)        : {total_alucinacoes_entidade/total_exemplos:.4f}
⚠️ Erros de Sintaxe (Prefixos)      : {total_alucinacoes_sintaxe/total_exemplos:.4f}
===================================================================================================="""

    print(relatorio_resumo)
    
    with open(arquivo_saida, 'w', encoding='utf-8') as f:
        f.write(relatorio_resumo + log_detalhado)
    print(f"\n💾 Relatório completo salvo em: {arquivo_saida}")

# =====================================================================
# EXECUÇÃO DO SCRIPT
# =====================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avaliar métricas reais executando SPARQL sobre HDT.")
    parser.add_argument("--resultados", required=True, help="JSON com as predições do Gemma")
    parser.add_argument("--saida", required=True, help="Caminho para salvar o relatório .txt")
    parser.add_argument("--titulo", default="Avaliação Fim-a-Fim Gemma", help="Título do relatório")
    parser.add_argument("--descricao", default="Gemma Pipeline de Alta Revocação", help="Descrição")
    parser.add_argument("--entidades", default="", help="Caminho para o JSON de entidades e classes")
    
    args = parser.parse_args()

    seu_doc_hdt = None
    try:
        seu_doc_hdt = HDTDocument("data/dbpedia/dbpedia2016-10/dbpedia2016-10.hdt")
    except Exception as e:
        print("Aviso: HDT Document secundário não carregado. Validação estrutural de entidades ignorada.")

    seu_vocab = None
    try:
        with open("vocabulario_universal_local.txt", 'r', encoding='utf-8') as f:
            seu_vocab = set(line.strip() for line in f if line.strip())
    except Exception as e:
        print("Aviso: Vocabulário local não encontrado. Validação estrutural de propriedades ignorada.")

    seu_dict_entidades = None
    if args.entidades and os.path.exists(args.entidades):
        try:
            with open(args.entidades, 'r', encoding='utf-8') as f:
                seu_dict_entidades = json.load(f)
            print("✅ JSON de entidades/classes carregado com sucesso.")
        except Exception as e:
            print(f"⚠️ Erro ao carregar JSON de entidades: {e}")

    avaliar_sparql(
        arquivo_resultados=args.resultados,
        arquivo_saida=args.saida,
        titulo_relatorio=args.titulo,
        descricao_modelo=args.descricao,
        hdt_doc=seu_doc_hdt,
        vocab_relacoes=seu_vocab,
        dict_entidades=seu_dict_entidades
    )