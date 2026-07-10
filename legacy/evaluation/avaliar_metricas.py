import argparse
import json
import re
import os
from datetime import datetime

# Importação segura do HDT
try:
    from hdt import HDTDocument
except ImportError:
    try:
        from rdflib_hdt import HDTDocument
    except ImportError:
        HDTDocument = None

# =====================================================================
# FUNÇÕES DE NORMALIZAÇÃO
# =====================================================================
def extrair_triplas(caminho_str):
    triplas = []
    partes = caminho_str.split("[SEP]")
    for parte in partes:
        elementos = [e.strip() for e in parte.split(">>") if e.strip()]
        if len(elementos) >= 2:
            triplas.append(tuple(elementos))
    return triplas

def extrair_todas_uris(triplas):
    uris = set()
    for t in triplas:
        for item in t:
            if ":" in item and not item.startswith("["): 
                uris.add(item)
    return uris

def extrair_esqueleto(caminho):
    esqueleto = re.sub(r'(dbr:|dbo:|dbp:|rdf:)[^\s]+', '<URI>', caminho)
    return esqueleto.strip()

def ignorar_dbo_dbp(caminho_str):
    return caminho_str.replace("dbp:", "dbo:")

def normalizar_ordem(caminho_str):
    partes = [p.strip() for p in caminho_str.split("[SEP]") if p.strip()]
    partes.sort()
    return " [SEP] ".join(partes)

def normalizar_direcao_str(caminho_str):
    triplas = extrair_triplas(caminho_str)
    partes_normalizadas = []
    
    for t in triplas:
        if len(t) >= 3:
            sujeito, objeto = sorted([t[0], t[2]])
            relacao = t[1]
            resto = t[3:]
            nova_t = [sujeito, relacao, objeto] + list(resto)
            partes_normalizadas.append(" >> ".join(nova_t))
        else:
            partes_normalizadas.append(" >> ".join(t))
            
    partes_normalizadas.sort()
    return " [SEP] ".join(partes_normalizadas)

def remover_tipos(caminho_str):
    partes = caminho_str.split("[SEP]")
    partes_filtradas = []
    for parte in partes:
        if "rdf:type" not in parte:
            partes_filtradas.append(parte.strip())
    return " [SEP] ".join(partes_filtradas)

def is_dbo_classe(uri):
    """Retorna True se for uma classe (ex: dbo:City) e False se for propriedade (ex: dbo:developer)"""
    if uri.startswith("dbo:"):
        nome = uri.split(":")[1]
        # Se a primeira letra do nome for maiúscula, é uma Classe Ontológica
        if nome and nome[0].isupper():
            return True
    return False

def classificar_alucinacao(uri, hdt_doc, vocab_relacoes, dict_entidades=None):
    # Remove caracteres residuais comuns de formatação ou pontuação
    uri = uri.strip().strip(".,)}") 

    if uri in ["rdf:type", "ASK", "COUNT"]:
        return None

    # Define o que a URI é baseado na convenção da DBpedia
    is_propriedade = uri.startswith("dbp:") or (uri.startswith("dbo:") and not is_dbo_classe(uri))
    is_entidade_ou_classe = uri.startswith("dbr:") or is_dbo_classe(uri)

    # ==========================================
    # FLUXO 1: AVALIAR RELAÇÕES (dbo:minúsculo, dbp:)
    # ==========================================
    if is_propriedade:
        if vocab_relacoes and uri in vocab_relacoes: 
            return None
            
        if hdt_doc is not None:
            prefixo_completo = "http://dbpedia.org/ontology/" if uri.startswith("dbo:") else "http://dbpedia.org/property/"
            uri_full = uri.replace("dbo:", prefixo_completo).replace("dbp:", prefixo_completo)
            
            # Busca se existe como predicado
            _, card_relacao = hdt_doc.search_triples("", uri_full, "")
            if card_relacao > 0: 
                return None 
                
        return "relacao"

    # ==========================================
    # FLUXO 2: AVALIAR ENTIDADES E CLASSES (dbr:, dbo:Maiúsculo)
    # ==========================================
    elif is_entidade_ou_classe:
        # 1. Validação instantânea pelo seu JSON (Fonte da Verdade)
        if dict_entidades is not None and uri in dict_entidades:
            return None
            
        # 2. Salva-vidas: Busca no HDT se não estiver no JSON
        if hdt_doc is not None:
            if uri.startswith("dbr:"):
                uri_full = uri.replace("dbr:", "http://dbpedia.org/resource/")
                _, card_suj = hdt_doc.search_triples(uri_full, "", "")
                if card_suj > 0: return None
                _, card_obj = hdt_doc.search_triples("", "", uri_full)
                if card_obj > 0: return None
                
            elif is_dbo_classe(uri):
                uri_full = uri.replace("dbo:", "http://dbpedia.org/ontology/")
                # Classes DBO geralmente aparecem como objeto da relação rdf:type
                _, card_classe = hdt_doc.search_triples("", "http://www.w3.org/1999/02/22-rdf-syntax-ns#type", uri_full)
                if card_classe > 0: return None
                
        return "entidade"

    return "sintaxe"
# =====================================================================
# MOTOR DE AVALIAÇÃO PRINCIPAL
# =====================================================================
def avaliar(arquivo_resultados, arquivo_saida, titulo_relatorio, descricao_modelo, hdt_doc=None, vocab_relacoes=None, dict_entidades=None):
    with open(arquivo_resultados, 'r', encoding='utf-8') as f:
        dados = json.load(f)

    total_precision = 0
    total_recall = 0
    total_exemplos = len(dados)
    
    exact_matches_estrito = 0
    exact_matches_direcao = 0
    skeleton_matches_estrito = 0
    skeleton_matches_direcao = 0
    exact_match_agnostico = 0
    skeleton_match_agnostico = 0
    exact_matches_estrito_dbo_dbp = 0
    exact_matches_direcao_dbo_dbp = 0

    total_alucinacoes_relacao = 0
    total_alucinacoes_entidade = 0
    total_alucinacoes_sintaxe = 0

    log_detalhado = "\n\n==================================================\n"
    log_detalhado += "📋 DETALHAMENTO POR PERGUNTA E CLASSIFICAÇÃO\n"
    log_detalhado += "==================================================\n"

    for item in dados:
        # AQUI É A MÁGICA DA COMPATIBILIDADE (T5 e GEMMA)
        gt_str = item.get('ground_truth', item.get('target_path_t5', item.get('target_text', '')))
        pred_str = item.get('prediction', item.get('prediction_path_corrected', ''))

        gt_triplas = set(extrair_triplas(gt_str))
        pred_triplas = set(extrair_triplas(pred_str))
        
        gt_sem_tipo = remover_tipos(gt_str)
        pred_sem_tipo = remover_tipos(pred_str)
        
        is_exact_agnostico = (gt_sem_tipo == pred_sem_tipo)
        if is_exact_agnostico: exact_match_agnostico += 1
            
        gabarito_esq_sem_tipo = normalizar_direcao_str(extrair_esqueleto(gt_sem_tipo))
        predicao_esq_sem_tipo = normalizar_direcao_str(extrair_esqueleto(pred_sem_tipo))
        is_skeleton_agnostico = (gabarito_esq_sem_tipo == predicao_esq_sem_tipo)
        if is_skeleton_agnostico: skeleton_match_agnostico += 1

        gt_norm = normalizar_ordem(gt_str)
        pred_norm = normalizar_ordem(pred_str)
        is_exact_estrito = (gt_norm == pred_norm)
        if is_exact_estrito: exact_matches_estrito += 1

        gabarito_esq = normalizar_ordem(extrair_esqueleto(gt_str))
        predicao_esq = normalizar_ordem(extrair_esqueleto(pred_str))
        is_skeleton_estrito = (gabarito_esq == predicao_esq)
        if is_skeleton_estrito: skeleton_matches_estrito += 1

        gt_dir = normalizar_direcao_str(gt_str)
        pred_dir = normalizar_direcao_str(pred_str)
        is_exact_direcao = (gt_dir == pred_dir)
        if is_exact_direcao: exact_matches_direcao += 1
            
        gt_esq_dir = normalizar_direcao_str(extrair_esqueleto(gt_str))
        pred_esq_dir = normalizar_direcao_str(extrair_esqueleto(pred_str))
        is_skeleton_direcao = (gt_esq_dir == pred_esq_dir)
        if is_skeleton_direcao: skeleton_matches_direcao += 1

        gt_dbo_dbp = ignorar_dbo_dbp(gt_str)
        pred_dbo_dbp = ignorar_dbo_dbp(pred_str)
        
        gt_norm_dbo_dbp = normalizar_ordem(gt_dbo_dbp)
        pred_norm_dbo_dbp = normalizar_ordem(pred_dbo_dbp)
        is_exact_estrito_dbo_dbp = (gt_norm_dbo_dbp == pred_norm_dbo_dbp)
        if is_exact_estrito_dbo_dbp: exact_matches_estrito_dbo_dbp += 1
        
        gt_dir_dbo_dbp = normalizar_direcao_str(gt_dbo_dbp)
        pred_dir_dbo_dbp = normalizar_direcao_str(pred_dbo_dbp)
        is_exact_direcao_dbo_dbp = (gt_dir_dbo_dbp == pred_dir_dbo_dbp)
        if is_exact_direcao_dbo_dbp: exact_matches_direcao_dbo_dbp += 1

        if is_exact_estrito: melhor_classe = "🎯 Classe 1: Exact Match Estrito (Perfeito)"
        elif is_exact_estrito_dbo_dbp: melhor_classe = "🤝 Classe 2: Exact Match Ontologia (Trocou dbo:/dbp:)"
        elif is_skeleton_estrito: melhor_classe = "🧩 Classe 3: Skeleton Match Estrito (Errou vocabulário)"
        elif is_exact_direcao: melhor_classe = "🔄 Classe 4: Exact Match Direção (Perfeito, mas invertido)"
        elif is_exact_direcao_dbo_dbp: melhor_classe = "🔀 Classe 5: Exact Match Direção + Ontologia"
        elif is_skeleton_direcao: melhor_classe = "🦴 Classe 6: Skeleton Match Direção"
        elif is_exact_agnostico: melhor_classe = "⚠️ Classe 7: Exact Match Agnóstico"
        elif is_skeleton_agnostico: melhor_classe = "⚠️ Classe 8: Skeleton Match Agnóstico"
        else: melhor_classe = "❌ Classe 9: Erro (Falha na estrutura lógica)"

        acertos = pred_triplas.intersection(gt_triplas)
        precision = len(acertos) / len(pred_triplas) if len(pred_triplas) > 0 else 0
        recall = len(acertos) / len(gt_triplas) if len(gt_triplas) > 0 else 0
        total_precision += precision
        total_recall += recall

        uris_pred = [uri for uri in extrair_todas_uris(pred_triplas) if not uri.startswith("[")]
        
        if vocab_relacoes is not None or hdt_doc is not None:
            for uri in uris_pred:
                tipo_erro = classificar_alucinacao(uri, hdt_doc, vocab_relacoes, dict_entidades=dict_entidades)
                if tipo_erro == "relacao": total_alucinacoes_relacao += 1
                elif tipo_erro == "entidade": total_alucinacoes_entidade += 1
                elif tipo_erro == "sintaxe": total_alucinacoes_sintaxe += 1
        
        pergunta_texto = item.get('input_prompt', item.get('question', item.get('pergunta', item.get('input_text', 'N/A'))))
        pergunta_texto = pergunta_texto.replace("translate question to dbpedia path: Question: ", "")
        
        log_detalhado += f"\n🔹 ID: {item.get('id', 'N/A')}\n"
        log_detalhado += f"📝 Pergunta: {pergunta_texto}\n"
        log_detalhado += f"🎯 Esperado: {gt_str}\n"
        log_detalhado += f"🤖 Obtido  : {pred_str}\n"
        log_detalhado += f"🏆 Diagnóstico: {melhor_classe}\n"
        log_detalhado += "-" * 70

    relatorio_resumo = f"""==================================================
📊 RELATÓRIO DE MÉTRICAS DO GRAFO
==================================================
TÍTULO: {titulo_relatorio}
DATA: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}
--------------------------------------------------
📝 CARACTERÍSTICAS / CONFIGURAÇÕES:
{descricao_modelo}
--------------------------------------------------
MÉTRICAS ALCANÇADAS (Baseado em {total_exemplos} amostras):

[MÉTRICAS SINTÁTICAS ESTRITAS]
🎯 Exact Match Estrito              : {(exact_matches_estrito/total_exemplos)*100:.2f}%
🤝 Exact Match (Tolerância dbo/dbp) : {(exact_matches_estrito_dbo_dbp/total_exemplos)*100:.2f}%
🧩 Skeleton Match Estrito           : {(skeleton_matches_estrito/total_exemplos)*100:.2f}%

[MÉTRICAS SEMÂNTICAS - IMUNE À INVERSÃO (A->B == B->A)]
🔄 Exact Match (Ignorando Direção)  : {(exact_matches_direcao/total_exemplos)*100:.2f}%
🔀 Exact Match (Direção + dbo/dbp)  : {(exact_matches_direcao_dbo_dbp/total_exemplos)*100:.2f}%
🦴 Skeleton Match (Ignorando Dir.)  : {(skeleton_matches_direcao/total_exemplos)*100:.2f}%

[MÉTRICAS AGNÓSTICAS - IGNORANDO TIPOS E URIS]
⚠️ Exact Match Agnóstico            : {(exact_match_agnostico/total_exemplos)*100:.2f}%
⚠️ Skeleton Match Agnóstico         : {(skeleton_match_agnostico/total_exemplos)*100:.2f}%

[MÉTRICAS DE COMPONENTES]
✅ Precisão Média (Triplas)         : {total_precision/total_exemplos:.4f}
📈 Recall Médio (Triplas)           : {total_recall/total_exemplos:.4f}
--------------------------------------------------
[DIAGNÓSTICO DE ALUCINAÇÕES (Média por pergunta)]
👻 Relações Inventadas              : {total_alucinacoes_relacao/total_exemplos:.4f}
👽 Entidades Fantasmas              : {total_alucinacoes_entidade/total_exemplos:.4f}
⚠️ Erros de Sintaxe                 : {total_alucinacoes_sintaxe/total_exemplos:.4f}
===================================================================================================="""

    print(relatorio_resumo)

    relatorio_completo = relatorio_resumo + log_detalhado
    with open(arquivo_saida, 'w', encoding='utf-8') as f:
        f.write(relatorio_completo)
    print(f"\n💾 Relatório salvo com sucesso em: {arquivo_saida}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avaliar métricas do modelo T5/Gemma.")
    parser.add_argument("--resultados", required=True, help="Caminho para o JSON de entrada")
    parser.add_argument("--saida", required=True, help="Caminho para salvar o TXT de saída")
    parser.add_argument("--titulo", default="Relatório de Avaliação", help="Título impresso no relatório")
    parser.add_argument("--descricao", default="Avaliação automatizada", help="Descrição do modelo/experimento")
    
    # Adicionando os arquivos de dependência ao Argparse
    parser.add_argument("--hdt_path", default="", help="Caminho para o HDT (opcional)")
    parser.add_argument("--vocab", default="", help="Caminho para o TXT de vocabulário (opcional)")
    

    parser.add_argument("--entidades_json", default="", help="Caminho para o JSON de entidades e classes")


    args = parser.parse_args()

    seu_doc_hdt = None
    if args.hdt_path and os.path.exists(args.hdt_path) and HDTDocument is not None:
        try:
            seu_doc_hdt = HDTDocument(args.hdt_path)
            print("✅ HDT carregado para avaliação de alucinações.")
        except Exception as e:
            print(f"⚠️ Erro ao carregar HDT: {e}")

    seu_vocab = None
    if args.vocab and os.path.exists(args.vocab):
        try:
            with open(args.vocab, 'r', encoding='utf-8') as f:
                seu_vocab = set(line.strip() for line in f if line.strip())
            print("✅ Vocabulário carregado para avaliação de alucinações.")
        except Exception as e:
            print(f"⚠️ Erro ao carregar Vocabulário: {e}")



    seu_dict_entidades = None
    if args.entidades_json and os.path.exists(args.entidades_json):
        try:
            with open(args.entidades_json, 'r', encoding='utf-8') as f:
                seu_dict_entidades = json.load(f)
            print("✅ JSON de entidades/classes carregado com sucesso.")
        except Exception as e:
            print(f"⚠️ Erro ao carregar JSON de entidades: {e}")


    avaliar(
        arquivo_resultados=args.resultados,
        arquivo_saida=args.saida,
        titulo_relatorio=args.titulo,
        descricao_modelo=args.descricao,
        hdt_doc=seu_doc_hdt,
        vocab_relacoes=seu_vocab,
        dict_entidades=seu_dict_entidades
    )