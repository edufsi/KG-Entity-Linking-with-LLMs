import json
import glob
import argparse
import os
import importlib
import sys
import re
import unicodedata

# Garante que o Python consiga importar a pasta 'src'
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
raiz_projeto = os.path.abspath(os.path.join(diretorio_atual, ".."))
if raiz_projeto not in sys.path:
    sys.path.insert(0, raiz_projeto)

# ==========================================
# 1. FUNÇÕES DE NORMALIZAÇÃO
# ==========================================
def normalizar_uri(uri):
    if not uri: return ""
    uri = str(uri).strip().strip("<>")
    
    uri = uri.replace("http://dbpedia.org/resource/Category:", "dbc:")
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://dbpedia.org/class/yago/", "yago:")
    if uri.startswith("dbr:Category:"): uri = uri.replace("dbr:Category:", "dbc:") 
        
    uri = uri.replace("http://www.wikidata.org/prop/direct/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/statement/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/qualifier/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/prop/", "wdt:")
    uri = uri.replace("http://www.wikidata.org/entity/", "wd:")
        
    uri = uri.strip()
    if uri in ["dbr:", "dbc:", "dbo:", "dbp:", "yago:", "wd:", "wdt:"]: return ""
    return uri

def extrair_k_do_caminho(caminho):
    match = re.search(r"_K(\d+(?:_\d+)*)", caminho, re.IGNORECASE)
    if match:
        numeros = match.group(1).split('_')
        return sum(int(num) for num in numeros)
    return 50

def carregar_dicionarios_kg(caminhos_dicts):
    kg_map = {}
    if not caminhos_dicts: return kg_map
    print("Carregando dicionarios para extracao do label oficial...")
    for caminho in caminhos_dicts:
        for c in glob.glob(caminho):
            with open(c, 'r', encoding='utf-8') as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    for key, value in dados.items():
                        chave_normalizada = normalizar_uri(key)
                        if chave_normalizada: kg_map[chave_normalizada] = value
    return kg_map

def carregar_gabarito(caminho_dataset, dataset_module=None):
    gabarito = {}
    if not caminho_dataset or not os.path.exists(caminho_dataset): return gabarito
    print(f"Carregando gabarito de: {caminho_dataset}")
    if dataset_module:
        adapter = importlib.import_module(dataset_module)
        func_carregar = getattr(adapter, "carregar_dataset_lcquad2", getattr(adapter, "carregar_dataset", None))
        for item in func_carregar(caminho_dataset):
            gabarito[item["pergunta"]] = [normalizar_uri(u) for u in item.get("uris_esperadas", []) if u]
    else:
        with open(caminho_dataset, 'r', encoding='utf-8') as f:
            dados = json.load(f)
            questoes = dados.get("questions", dados if isinstance(dados, list) else [])
            for item in questoes:
                pergunta = item.get("question", item.get("pergunta", ""))
                if isinstance(pergunta, list) and len(pergunta) > 0 and isinstance(pergunta[0], dict):
                    pergunta = next((q.get("string") for q in pergunta if q.get("language") == "en"), pergunta[0].get("string", ""))
                uris = item.get("target_uris", item.get("uris_esperadas", []))
                gabarito[pergunta] = [normalizar_uri(u) for u in uris if u]
    return gabarito

def obter_label_gold(uri, kg_map):
    dados_kg = kg_map.get(uri)
    if not dados_kg and uri.endswith(')'): dados_kg = kg_map.get(uri.rstrip(')'))
    if isinstance(dados_kg, str):
        return dados_kg.lower().strip()
    if isinstance(dados_kg, dict):
        for chave_label in ("name", "label", "title"):
            if dados_kg.get(chave_label):
                return str(dados_kg[chave_label]).lower().strip()

    # Q-nodes nao carregam um nome legivel na URI. Sem o dicionario, nao e
    # possivel afirmar se a entidade tem uma mencao clara na pergunta.
    if uri.startswith("wd:"):
        return ""
    
    uri_limpa = re.sub(r'^(dbr:|dbo:|dbc:|wd:|wdt:|dbp:|yago:)', '', uri)
    uri_limpa = uri_limpa.replace('_', ' ')
    uri_limpa = re.sub(r'\(.*?\)', '', uri_limpa).strip()
    uri_limpa = re.sub(r'(?<!^)(?=[A-Z])', ' ', uri_limpa)
    return re.sub(r'\s+', ' ', uri_limpa).lower().strip()

def limpar_mencao_llm(mencao_bruta):
    if "'" in mencao_bruta:
        partes = mencao_bruta.split("'")
        if len(partes) >= 3: return partes[1].lower().strip()
    return mencao_bruta.lower().strip()


def normalizar_texto_comparacao(texto):
    """Normaliza texto sem apagar as fronteiras de palavras para os n-gramas."""
    texto = unicodedata.normalize("NFKD", str(texto).lower())
    texto = "".join(caractere for caractere in texto if not unicodedata.combining(caractere))
    texto = texto.replace("&", " and ").replace("_", " ")
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def distancia_levenshtein(texto_a, texto_b):
    """Implementacao local para deixar a classificacao independente de pacotes extras."""
    if texto_a == texto_b:
        return 0
    if not texto_a:
        return len(texto_b)
    if not texto_b:
        return len(texto_a)
    if len(texto_a) < len(texto_b):
        texto_a, texto_b = texto_b, texto_a

    anterior = list(range(len(texto_b) + 1))
    for indice_a, caractere_a in enumerate(texto_a, start=1):
        atual = [indice_a]
        for indice_b, caractere_b in enumerate(texto_b, start=1):
            atual.append(min(
                anterior[indice_b] + 1,
                atual[indice_b - 1] + 1,
                anterior[indice_b - 1] + (caractere_a != caractere_b),
            ))
        anterior = atual
    return anterior[-1]


def similaridade_levenshtein(texto_a, texto_b):
    tamanho_referencia = max(len(texto_a), len(texto_b), 1)
    return 1 - (distancia_levenshtein(texto_a, texto_b) / tamanho_referencia)


def limite_distancia_mencao(tamanho_label):
    """Tolerancia pequena para grafias proximas, proporcional ao tamanho do nome."""
    if tamanho_label <= 4:
        return 0
    if tamanho_label <= 8:
        return 1
    if tamanho_label <= 15:
        return 2
    if tamanho_label <= 24:
        return 3
    return max(4, round(tamanho_label * 0.15))


def analisar_mencao_no_enunciado(pergunta, label_gold):
    """Encontra o n-grama da pergunta mais proximo do rotulo da entidade."""
    label_normalizado = normalizar_texto_comparacao(label_gold)
    tokens_pergunta = normalizar_texto_comparacao(pergunta).split()
    tokens_label = label_normalizado.split()
    if not label_normalizado or not tokens_pergunta:
        return None

    tamanho_base = len(tokens_label)
    tamanhos_ngram = range(max(1, tamanho_base - 1), min(len(tokens_pergunta), tamanho_base + 1) + 1)
    melhor = None
    for tamanho in tamanhos_ngram:
        for inicio in range(len(tokens_pergunta) - tamanho + 1):
            ngram = " ".join(tokens_pergunta[inicio : inicio + tamanho])
            distancia = distancia_levenshtein(label_normalizado, ngram)
            candidato = (distancia, abs(len(ngram) - len(label_normalizado)), ngram)
            if melhor is None or candidato < melhor[0]:
                melhor = (candidato, ngram)

    distancia, _, _ = melhor[0]
    ngram = melhor[1]
    tamanho_referencia = max(len(label_normalizado), len(ngram), 1)
    similaridade = 1 - (distancia / tamanho_referencia)
    limite = limite_distancia_mencao(len(label_normalizado.replace(" ", "")))
    mencao_clara = distancia <= limite
    return {
        "label_gold": label_gold,
        "label_normalizado": label_normalizado,
        "mencao_mais_proxima": ngram,
        "distancia_levenshtein": distancia,
        "similaridade_levenshtein": round(similaridade, 4),
        "limite_distancia": limite,
        "classificacao": "facil" if mencao_clara else "dificil",
    }


def novo_contador_dificuldade():
    return {"total": 0, "recuperadas_no_top_k": 0}


def resumir_estatisticas_dificuldade(estatisticas):
    resumo = {}
    for estrategia, dados in estatisticas.items():
        grupos = {}
        for grupo in ("facil", "dificil"):
            contador = dados["dificuldade"][grupo]
            total = contador["total"]
            grupos[grupo] = {
                **contador,
                "recall_recuperacao_no_top_k": round(
                    contador["recuperadas_no_top_k"] / total, 4
                ) if total else None,
            }
        perguntas = dados["mencoes_llm"]["perguntas"]
        resumo[estrategia] = {
            "mencoes_extraidas_llm": {
                **dados["mencoes_llm"],
                "media_por_pergunta": round(
                    dados["mencoes_llm"]["total"] / perguntas, 4
                ) if perguntas else 0.0,
            },
            "entidades_do_gabarito_por_dificuldade": grupos,
            "entidades_sem_label_para_classificacao": dados["sem_label"],
        }
    return resumo

# ==========================================
# 2. GERAÇÃO DA ANÁLISE (EXACT MATCH vs @K)
# ==========================================
def categorizar_uri(uri):
    uri = normalizar_uri(uri)
    if uri.startswith("dbr:") or uri.startswith("dbc:") or uri.startswith("wd:"): return "recurso"
    elif uri.startswith("yago:"): return "classe_yago"
    elif uri.startswith("dbo:") and len(uri) > 4 and uri[4].isupper(): return "classe_ontologia"
    return "ignorar" # Trata propriedades e lixos como ignorar

def gerar_analise_em_vs_k(arquivos, caminho_dataset, dataset_module, kg_map=None):
    if not arquivos: return
    kg_map = kg_map or {}
    gabarito = carregar_gabarito(caminho_dataset, dataset_module)
    dados_agrupados = {}
    estrategias = []

    for arquivo in arquivos:
        nome_estrategia = os.path.basename(arquivo).replace(".jsonl", "").replace("log_qualitativo_", "")
        if nome_estrategia not in estrategias:
            estrategias.append(nome_estrategia)
        k_max = extrair_k_do_caminho(nome_estrategia)
        
        with open(arquivo, 'r', encoding='utf-8') as f:
            for linha in f:
                if not linha.strip(): continue
                try: dados = json.loads(linha)
                except: continue
                
                pergunta = dados.get("pergunta")
                if not pergunta or pergunta not in gabarito or not gabarito[pergunta]: continue
                if pergunta not in dados_agrupados: dados_agrupados[pergunta] = {"gabarito": gabarito[pergunta], "logs": {}}
                
                etapa_1 = dados.get("etapa_1_extracao", {})
                mencoes_llm = [
                    f"'{e.get('name', '')}'" + (f" (Desc: {e.get('description', '')})" if e.get('description') else "")
                    if isinstance(e, dict) else f"'{e}'"
                    for e in etapa_1.get("entidades_geradas", [])
                ]
                
                etapa_2 = dados.get("etapa_2_faiss", dados.get("etapa_2_bm25", dados.get("etapa_2_hibrida", {})))
                cands_brutos = etapa_2.get("lista_candidatos_recuperados", etapa_2.get("lista_candidatos_faiss_e_bm25", []))
                
                if cands_brutos and isinstance(cands_brutos[0], list):
                    candidatos_por_mencao = cands_brutos
                else:
                    candidatos_por_mencao = [cands_brutos[i : i + k_max] for i in range(0, len(cands_brutos), k_max)]
                
                # Vamos apenas normalizar as sublistas
                candidatos_normalizados = []
                for sublista in candidatos_por_mencao:
                    candidatos_normalizados.append([normalizar_uri(c) for c in sublista])

                dados_agrupados[pergunta]["logs"][nome_estrategia] = {
                    "mencoes_limpas": [limpar_mencao_llm(m) for m in mencoes_llm],
                    "candidatos_por_mencao": candidatos_normalizados,
                    "k_max": k_max,
                }

    k_vals = [1, 2, 3, 5, 10, 20, 50]
    
    estatisticas = {
        est: {
            "EM_TRUE": {"total": 0, "hits_at_k": {k: 0 for k in k_vals}},
            "EM_FALSE": {"total": 0, "hits_at_k": {k: 0 for k in k_vals}, "soma_sim_prox": 0.0},
            "mencoes_llm": {"total": 0, "perguntas": 0},
            "dificuldade": {
                "facil": novo_contador_dificuldade(),
                "dificil": novo_contador_dificuldade(),
            },
            "sem_label": 0,
        } for est in estrategias
    }
    duplas_entidade_pergunta = []
    
    for pergunta, infos in dados_agrupados.items():
        esperadas = set(infos["gabarito"])

        for est, log_est in infos["logs"].items():
            estatisticas[est]["mencoes_llm"]["perguntas"] += 1
            estatisticas[est]["mencoes_llm"]["total"] += len(log_est["mencoes_limpas"])
        
        for uri_gold in esperadas:
            # FILTRO: Pula propriedades para não inflar o denominador
            if categorizar_uri(uri_gold) == "ignorar": 
                continue
                
            label_gold = obter_label_gold(uri_gold, kg_map)
            if not label_gold:
                for est in infos["logs"]:
                    estatisticas[est]["sem_label"] += 1
                continue

            analise_mencao = analisar_mencao_no_enunciado(pergunta, label_gold)
            if not analise_mencao:
                continue
            dupla = {
                "pergunta": pergunta,
                "uri_gold": uri_gold,
                **analise_mencao,
                "resultados_por_estrategia": {},
            }
            
            for est in estrategias:
                if est not in infos["logs"]: continue
                
                log_est = infos["logs"][est]
                mencoes = log_est["mencoes_limpas"]
                cands_por_mencao = log_est["candidatos_por_mencao"]
                
                teve_em = any(m == label_gold for m in mencoes)
                
                # Acha o MELHOR RANK em que a URI apareceu, independente de qual menção a achou
                melhor_rank = 999999
                for sublista in cands_por_mencao:
                    if uri_gold in sublista:
                        pos = sublista.index(uri_gold) + 1
                        if pos < melhor_rank:
                            melhor_rank = pos

                grupo_dificuldade = analise_mencao["classificacao"]
                contador_dificuldade = estatisticas[est]["dificuldade"][grupo_dificuldade]
                contador_dificuldade["total"] += 1
                recuperada_no_top_k = melhor_rank <= log_est["k_max"]
                if recuperada_no_top_k:
                    contador_dificuldade["recuperadas_no_top_k"] += 1
                dupla["resultados_por_estrategia"][est] = {
                    "recuperada_no_top_k": recuperada_no_top_k,
                    "melhor_rank": melhor_rank if melhor_rank != 999999 else None,
                    "k_do_estudo": log_est["k_max"],
                }
                
                if teve_em:
                    grupo = "EM_TRUE"
                    estatisticas[est][grupo]["total"] += 1
                else:
                    grupo = "EM_FALSE"
                    estatisticas[est][grupo]["total"] += 1
                    best_sim = max([similaridade_levenshtein(m, label_gold) for m in mencoes] + [0.0])
                    estatisticas[est][grupo]["soma_sim_prox"] += best_sim
                
                for k in k_vals:
                    if melhor_rank <= k:
                        estatisticas[est][grupo]["hits_at_k"][k] += 1

            duplas_entidade_pergunta.append(dupla)

    arquivo_saida = os.path.join(os.path.dirname(arquivos[0]), "RELATORIO_VELOCIDADE_RECUPERACAO.txt")
    arquivo_saida_json = os.path.join(os.path.dirname(arquivos[0]), "RELATORIO_DIFICULDADE_ENTIDADES.json")
    print(f"Escrevendo relatorio em: {arquivo_saida}")

    resumo_dificuldade = resumir_estatisticas_dificuldade(estatisticas)
    dados_saida_json = {
        "metodologia": {
            "classificacao": (
                "Uma entidade e facil quando o melhor n-grama da pergunta esta dentro "
                "do limite de Levenshtein proporcional ao tamanho do label; caso contrario, e dificil."
            ),
            "acerto": (
                "A entidade foi recuperada em alguma lista de candidatos ate o K configurado "
                "para aquela estrategia."
            ),
            "mencoes_llm": "Contagem de entidades_geradas na primeira etapa, por pergunta processada.",
        },
        "resumo_por_estrategia": resumo_dificuldade,
        "duplas_entidade_gabarito_mencao_pergunta": duplas_entidade_pergunta,
    }
    with open(arquivo_saida_json, "w", encoding="utf-8") as f_json:
        json.dump(dados_saida_json, f_json, indent=2, ensure_ascii=False)
    print(f"Escrevendo relatorio estruturado em: {arquivo_saida_json}")

    with open(arquivo_saida, 'w', encoding='utf-8') as f_out:
        f_out.write("=" * 80 + "\n")
        f_out.write("📈 VELOCIDADE DE RECUPERACAO (Recall@K) BASEADA NO EXACT MATCH\n")
        f_out.write("=" * 80 + "\n\n")

        for est in estrategias:
            f_out.write(f"🚀 ESTRATÉGIA: {est}\n")
            f_out.write("-" * 80 + "\n")
            
            for grupo, nome_grupo in [("EM_TRUE", "🟩 QUANDO HOUVE EXACT MATCH DA MENÇÃO"), 
                                      ("EM_FALSE", "🟥 QUANDO A MENÇÃO FALHOU (SÓ APROXIMOU)")]:
                
                dados_grupo = estatisticas[est][grupo]
                total = dados_grupo["total"]
                
                if total == 0:
                    f_out.write(f"{nome_grupo} (Total: 0 URIs)\n\n")
                    continue
                
                texto_extra = ""
                if grupo == "EM_FALSE":
                    sim_media = dados_grupo["soma_sim_prox"] / total
                    texto_extra = f" | Similaridade Levenshtein média: {sim_media:.2f}"
                
                f_out.write(f"{nome_grupo} (Total: {total} URIs{texto_extra})\n")
                
                for k in k_vals:
                    hits = dados_grupo["hits_at_k"][k]
                    taxa = (hits / total) * 100
                    f_out.write(f"   -> Recall @ {k:2d} : {taxa:5.1f}%  ({hits}/{total})\n")
                f_out.write("\n")
            f_out.write("\n")

        f_out.write("=" * 80 + "\n")
        f_out.write("MENCOES DA LLM E RECUPERACAO POR DIFICULDADE\n")
        f_out.write("=" * 80 + "\n\n")
        for est, resumo in resumo_dificuldade.items():
            mencoes = resumo["mencoes_extraidas_llm"]
            f_out.write(
                f"{est}: {mencoes['total']} mencoes em {mencoes['perguntas']} perguntas "
                f"(media {mencoes['media_por_pergunta']:.2f})\n"
            )
            for grupo in ("facil", "dificil"):
                dados_grupo = resumo["entidades_do_gabarito_por_dificuldade"][grupo]
                recall = dados_grupo["recall_recuperacao_no_top_k"]
                recall_texto = "N/A" if recall is None else f"{recall * 100:.1f}%"
                f_out.write(
                    f"   {grupo.upper()}: {recall_texto} "
                    f"({dados_grupo['recuperadas_no_top_k']}/{dados_grupo['total']})\n"
                )
            f_out.write(
                f"   Sem label para classificar: {resumo['entidades_sem_label_para_classificacao']}\n\n"
            )

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arquivos", nargs='+', required=True)
    parser.add_argument("--dataset", type=str, required=True)
    parser.add_argument("--dataset_module", type=str, required=True)
    parser.add_argument("--dicts", nargs='*', default=[])
    args = parser.parse_args()
    
    lista_arquivos = []
    for caminho in args.arquivos:
        lista_arquivos.extend(glob.glob(caminho))
        
    kg_map = carregar_dicionarios_kg(args.dicts)
    gerar_analise_em_vs_k(lista_arquivos, args.dataset, args.dataset_module, kg_map)
