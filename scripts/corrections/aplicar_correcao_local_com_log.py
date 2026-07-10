import json
import re
import numpy as np
import logging
import argparse
import os
from tqdm import tqdm
from sentence_transformers import SentenceTransformer
from hdt import HDTDocument  

# ==========================================
# FUNÇÕES DE CONVERSÃO DE SPARQL PARA CAMINHO
# ==========================================
def limpar_uri(uri):
    uri = uri.strip('<>') 
    uri = uri.replace("http://dbpedia.org/resource/", "dbr:")
    uri = uri.replace("http://dbpedia.org/ontology/", "dbo:")
    uri = uri.replace("http://dbpedia.org/property/", "dbp:")
    uri = uri.replace("http://www.w3.org/1999/02/22-rdf-syntax-ns#type", "rdf:type")
    uri = uri.replace("http://www.w3.org/2000/01/rdf-schema#type", "rdfs:type")
    return uri

def processar_query_para_t5(query_sparql):
    if not query_sparql: return ""
    var_resposta = None
    is_ask = False
    is_count = False

    # 1. Identifica o tipo de query
    if re.search(r'\bASK\b', query_sparql, re.IGNORECASE):
        is_ask = True
    else:
        match_select = re.search(r'SELECT\s+(?:DISTINCT\s+)?(?:COUNT\s*\(\s*)?(\?[a-zA-Z0-9_]+)', query_sparql, re.IGNORECASE)
        if match_select:
            var_resposta = match_select.group(1)
            if re.search(r'COUNT\s*\(', query_sparql, re.IGNORECASE):
                is_count = True
        else:
            return ""

    query_normalizada = query_sparql
    
    # 2. Substituição segura de variáveis
    if var_resposta:
        todas_variaveis = re.findall(r'\?[a-zA-Z0-9_]+', query_sparql)
        variaveis_unicas = list(dict.fromkeys(todas_variaveis))
        
        mapa_variaveis = {}
        contador_var = 1
        
        for var in variaveis_unicas:
            if var == var_resposta: mapa_variaveis[var] = "[ANS]"
            else:
                mapa_variaveis[var] = f"[VAR{contador_var}]"
                contador_var += 1
                
        for var_original, var_nova in mapa_variaveis.items():
            # CORREÇÃO 1: re.escape protege o "?" real da variável.
            # (?!\w) garante que se temos "?uri" e "?uri2", o código não substitua errado.
            query_normalizada = re.sub(re.escape(var_original) + r'(?!\w)', var_nova, query_normalizada)

    # CORREÇÃO 4: Removemos o "?" do (.*?) para abraçar chaves aninhadas sem cortar a query.
    match_where = re.search(r'WHERE\s*{(.*)}', query_normalizada, re.IGNORECASE | re.DOTALL)
    if not match_where: return ""
    
    where_clause = match_where.group(1).strip()
    
    # CORREÇÃO 2: Padrão Elemento turbinado! 
    # Agora ele aceita: <URIs>, [Variaveis], "Literais"@lang e prefixos:dbr
    padrao_elem = r'(<[^>]+>|\[[A-Z0-9]+\]|"[^"]+"[^\s]*|(?:dbr|dbo|dbp|rdf|rdfs):[^\s]+)'
    padrao_triplo = padrao_elem + r'\s+' + padrao_elem + r'\s+' + padrao_elem
    
    triplos = re.findall(padrao_triplo, where_clause)
    
    caminhos = []
    for s, p, o in triplos:
        # CORREÇÃO 3: Tira os pontos finais e chaves que podem ter grudado no final do Objeto
        s_limpo = limpar_uri(s).rstrip('. }')
        p_limpo = limpar_uri(p).rstrip('. }')
        o_limpo = limpar_uri(o).rstrip('. }')
        
        caminhos.append(f"{s_limpo} >> {p_limpo} >> {o_limpo}")
        
    if not caminhos: return ""
        
    caminhos.sort()
    target_text = " [SEP] ".join(caminhos)
    
    if is_ask: target_text = f"ASK >> {target_text}"
    elif is_count: target_text = f"COUNT >> {target_text}"
        
    return target_text

def extrair_triplas(caminho_str):
    triplas = []
    partes = caminho_str.split("[SEP]")
    for parte in partes:
        elementos = [e.strip() for e in parte.split(">>") if e.strip()]
        if len(elementos) >= 2:
            triplas.append(tuple(elementos))
    return triplas

# ==========================================
# CLASSE DO CORRETOR
# ==========================================
class CorretorRelacoes:
    def __init__(self, caminho_hdt, limite_similaridade=0.6):
        print("🧠 Inicializando o motor semântico (SentenceTransformers)...")
        self.modelo = SentenceTransformer('all-MiniLM-L6-v2')
        self.limite_similaridade = limite_similaridade
        self.cache_entidades = {} 
        
        print(f"⏳ Carregando banco HDT de {caminho_hdt} para o Corretor...")
        self.documento_hdt = HDTDocument(caminho_hdt)
        print("✅ Banco HDT carregado com sucesso!")

    def _limpar_uri(self, uri):
        nome = uri.split(':')[-1]
        return re.sub(r'([a-z])([A-Z])', r'\1 \2', nome).lower()

    def _puxar_propriedades_dbpedia(self, entidade):
        if entidade in self.cache_entidades:
            return self.cache_entidades[entidade]

        uri = entidade.replace("dbr:", "http://dbpedia.org/resource/")
        propriedades_saida = set()
        propriedades_entrada = set()
        
        try:
            triplas_saida, _ = self.documento_hdt.search_triples(uri, "", "")
            for s, p, o in triplas_saida: propriedades_saida.add(p)
                
            triplas_entrada, _ = self.documento_hdt.search_triples("", "", uri)
            for s, p, o in triplas_entrada: propriedades_entrada.add(p)
                
            def formatar_props(props_brutas):
                props_formatadas = []
                for p in props_brutas:
                    if "http://dbpedia.org/ontology/" in p: 
                        props_formatadas.append(p.replace("http://dbpedia.org/ontology/", "dbo:"))
                    elif "http://dbpedia.org/property/" in p: 
                        props_formatadas.append(p.replace("http://dbpedia.org/property/", "dbp:"))
                return list(set(props_formatadas))

            resultado = {'saida': formatar_props(propriedades_saida), 'entrada': formatar_props(propriedades_entrada)}
            self.cache_entidades[entidade] = resultado
            return resultado
            
        except Exception as e:
            logging.warning(f"[FALHA HDT] Não foi possível consultar a entidade: {entidade}. Erro: {e}")
            resultado_vazio = {'saida': [], 'entrada': []}
            self.cache_entidades[entidade] = resultado_vazio
            return resultado_vazio

    def _extrair_relacoes_alvo_da_entidade(self, gt_str, entidade_foco):
        triplas_gt = extrair_triplas(gt_str)
        relacoes = []
        for t in triplas_gt:
            if len(t) >= 3:
                if t[0] == entidade_foco or t[2] == entidade_foco:
                    relacoes.append(t[1])
        return list(dict.fromkeys(relacoes))

    def corrigir(self, tripla, gt_str, id_pergunta="Desconhecido"):
        if len(tripla) < 3: return tripla
        
        e1, rel, e2 = tripla[0], tripla[1], tripla[2]
        resto_malformado = tripla[3:] 
        
        if not (rel.startswith("dbo:") or rel.startswith("dbp:")):
            return tripla

        if e1.startswith("dbr:"):
            entidade_foco, dir_predita, outra_entidade = e1, 'saida', e2
        elif e2.startswith("dbr:"):
            entidade_foco, dir_predita, outra_entidade = e2, 'entrada', e1
        else:
            return tripla

        propriedades_dic = self._puxar_propriedades_dbpedia(entidade_foco)
        candidatos = [(p, 'saida') for p in propriedades_dic['saida']] + [(p, 'entrada') for p in propriedades_dic['entrada']]
        
        if not candidatos: return tripla
        if rel in propriedades_dic[dir_predita]: return tripla

        relacoes_esperadas = self._extrair_relacoes_alvo_da_entidade(gt_str, entidade_foco)
        todas_props_reais = propriedades_dic['saida'] + propriedades_dic['entrada']
        esperadas_sobreviventes = [r for r in relacoes_esperadas if r in todas_props_reais]

        palavra_alucinada = self._limpar_uri(rel)
        palavras_reais = [self._limpar_uri(c[0]) for c in candidatos]

        emb_alucinada = self.modelo.encode(palavra_alucinada)
        emb_reais = self.modelo.encode(palavras_reais)

        norma_a = np.linalg.norm(emb_alucinada)
        normas_r = np.linalg.norm(emb_reais, axis=1)
        normas_r[normas_r == 0] = 1e-10 
        
        similaridades = np.dot(emb_reais, emb_alucinada) / (normas_r * norma_a)
        
        n_top = min(3, len(similaridades))
        indices_top = np.argsort(similaridades)[-n_top:][::-1]
        indice_vencedor = indices_top[0]
        
        top_info = ", ".join([f"{candidatos[i][0]} [{candidatos[i][1]}] ({similaridades[i]:.2f})" for i in indices_top])
        
        if similaridades[indice_vencedor] >= self.limite_similaridade:
            relacao_nova, direcao_nova = candidatos[indice_vencedor]
            
            if direcao_nova == 'saida': nova_tripla = [entidade_foco, relacao_nova, outra_entidade]
            else: nova_tripla = [outra_entidade, relacao_nova, entidade_foco]
            
            aviso_inversao = " 🔄 (Invertida!)" if dir_predita != direcao_nova else ""
            if relacao_nova in relacoes_esperadas: status_temporal = f"🎉 CORREÇÃO PERFEITA!{aviso_inversao}"
            elif len(esperadas_sobreviventes) > 0: status_temporal = f"⚠️ ALVO PERDIDO! (Gabarito {esperadas_sobreviventes}, salvou {relacao_nova})"
            else: status_temporal = f"⏳ TEMPORAL DRIFT! (Salvou com {relacao_nova})"

            logging.info(f"\n[CORRIGIDO] ID: {id_pergunta} | Ent: {entidade_foco}\n ❌ Alucinado: {rel} ({dir_predita})\n 🎯 Gabarito: {relacoes_esperadas}\n {status_temporal}\n 🔍 Top 3: [{top_info}]")
            return nova_tripla + resto_malformado
            
        else:
            if len(relacoes_esperadas) == 0: status_temporal = f"❓ ALUCINAÇÃO SEVERA"
            elif len(esperadas_sobreviventes) > 0: status_temporal = f"⚠️ ALVO PERDIDO! (Score muito baixo)"
            else: status_temporal = f"⏳ TEMPORAL DRIFT PURO!"

            logging.info(f"\n[REJEITADO] ID: {id_pergunta} | Ent: {entidade_foco}\n ❌ Alucinado: {rel} ({dir_predita})\n 🎯 Gabarito: {relacoes_esperadas}\n {status_temporal}\n ⛔ Rejeitada: {candidatos[indice_vencedor][0]} (Score: {similaridades[indice_vencedor]:.2f})")
        return tripla

# ==========================================
# PROCESSADOR UNIVERSAL
# ==========================================
def processar_arquivo(arquivo_entrada, arquivo_saida, caminho_hdt, threshold, arquivo_log):
    print(f"📂 Lendo resultados de: {arquivo_entrada}")
    with open(arquivo_entrada, 'r', encoding='utf-8') as f:
        dados = json.load(f)

    # Configuração dinâmica do Log
    for handler in logging.root.handlers[:]:
        logging.root.removeHandler(handler)
    logging.basicConfig(filename=arquivo_log, level=logging.INFO, format='%(message)s', encoding='utf-8')
    open(arquivo_log, 'w', encoding='utf-8').close() # Limpa o log antigo
    
    corretor = CorretorRelacoes(caminho_hdt=caminho_hdt, limite_similaridade=threshold)
    estatisticas = {"avaliados": 0, "corrigidos": 0}

    logging.info(f"=== INÍCIO DO LOG DE CORREÇÕES (Threshold: {threshold}) ===\n")
    print(f"🚀 Iniciando correção de triplas (Log: {arquivo_log})...")
    
    for item in tqdm(dados, desc="Processando e Corrigindo"):
        is_gemma_format = "sparql_gemma" in item
        
        if is_gemma_format:
            query_bruta = item.get("sparql_gemma", "")
            caminho_str = processar_query_para_t5(query_bruta)
            
            # --- AJUSTE: Converte o SPARQL esperado em Caminho ---
            sparql_esperado = item.get("sparql_esperado", "")
            gt_str = processar_query_para_t5(sparql_esperado)
            
            item["prediction_path_raw"] = caminho_str
            
            # Cria as chaves que o avaliar_metricas.py vai procurar!
            item["target_text"] = gt_str
            item["input_text"] = item.get("pergunta", "N/A")
            
        else:
            caminho_str = item.get('prediction', '')
            gt_str = item.get('ground_truth', '')
            
        id_pergunta = item.get('id', 'N/A')
        
        if not caminho_str: 
            if is_gemma_format: item["prediction_path_corrected"] = ""
            continue

        partes = caminho_str.split("[SEP]")
        caminho_corrigido = []
        
        for parte in partes:
            elementos = [e.strip() for e in parte.split(">>") if e.strip()]
            
            if len(elementos) >= 3:
                estatisticas["avaliados"] += 1
                nova_tripla = corretor.corrigir(elementos, gt_str, id_pergunta)
                
                if nova_tripla[1] != elementos[1]:
                    estatisticas["corrigidos"] += 1
                
                caminho_corrigido.append(" >> ".join(nova_tripla))
            else:
                caminho_corrigido.append(" >> ".join(elementos))
                
        caminho_final = " [SEP] ".join(caminho_corrigido)
        if is_gemma_format:
            item["prediction_path_corrected"] = caminho_final
        else:
            item['prediction'] = caminho_final

    print("\n" + "="*50)
    print("✅ PROCESSO DE CORREÇÃO CONCLUÍDO!")
    print(f"🔍 Triplas avaliadas: {estatisticas['avaliados']}")
    print(f"🛠️ Triplas corrigidas: {estatisticas['corrigidos']}")
    print(f"💾 Resultados salvos em: {arquivo_saida}")
    
    with open(arquivo_saida, 'w', encoding='utf-8') as f:
        json.dump(dados, f, indent=4, ensure_ascii=False)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Corretor Semântico de Relações DBpedia usando HDT")
    
    parser.add_argument("--input", type=str, required=True, help="JSON de entrada (saída do T5 ou Gemma)")
    parser.add_argument("--output", type=str, required=True, help="JSON de saída corrigido")
    parser.add_argument("--hdt_path", type=str, default="dbpedia2016-10/dbpedia2016-10.hdt", help="Caminho para o arquivo .hdt da DBpedia")
    parser.add_argument("--threshold", type=float, default=0.0, help="Limiar de similaridade (cosine similarity) para aceitar a correção")
    parser.add_argument("--log_file", type=str, default="log_correcoes_universal.txt", help="Caminho do arquivo de log")

    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"❌ ERRO: O arquivo de entrada '{args.input}' não existe.")
        exit(1)
        
    if not os.path.exists(args.hdt_path):
        print(f"❌ ERRO CRÍTICO: O arquivo HDT '{args.hdt_path}' não foi encontrado. A correção falhará.")
        exit(1)

    processar_arquivo(
        arquivo_entrada=args.input, 
        arquivo_saida=args.output, 
        caminho_hdt=args.hdt_path, 
        threshold=args.threshold,
        arquivo_log=args.log_file
    )