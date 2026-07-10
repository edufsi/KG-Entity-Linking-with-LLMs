import json
import re

def extrair_uris_e_validadores(sparql_query):
    """
    Varre a query SPARQL e extrai:
    1. A lista de URIs completas (target_uris) para salvar no JSON.
    2. O conjunto de entidades curtas (dbr:Entidade e dbo:Classe) para a purga local.
    """
    target_uris = set()
    entidades_para_validar = set() # Renomeado para abranger dbr e dbo
    
    # ==============================================================
    # BLINDAGEM: Remove as declarações de PREFIX 
    # ==============================================================
    sparql_sem_prefixos = re.sub(r'PREFIX\s+[a-zA-Z0-9_\-]+:\s*<[^>]+>', '', sparql_query, flags=re.IGNORECASE)
    
    # 1. Capturar URLs completas que já estão entre < >
    urls_completas = re.findall(r'<([^>]+)>', sparql_sem_prefixos)
    for url in urls_completas:
        if url.startswith("http"):
            target_uris.add(url)
            
            # Se for uma entidade DBpedia (Recurso)
            if url.startswith("http://dbpedia.org/resource/"):
                nome = url.split('/')[-1]
                if nome:
                    entidades_para_validar.add(f"dbr:{nome}")
                    
            # Se for uma Classe da Ontologia DBpedia (Começa com Maiúscula)
            elif url.startswith("http://dbpedia.org/ontology/"):
                nome = url.split('/')[-1]
                if nome and nome[0].isupper():
                    entidades_para_validar.add(f"dbo:{nome}")
                
    # 2. Capturar prefixos curtos (dbr:, res:, dbo:, dbp:) e expandi-los
    prefixos = re.finditer(r'\b(dbr|res|dbo|dbp):([a-zA-Z0-9_\-\(\)\.\,\'\+]+)', sparql_sem_prefixos)
    for match in prefixos:
        prefixo = match.group(1)
        nome = match.group(2)
        
        if prefixo in ['dbr', 'res']:
            target_uris.add(f"http://dbpedia.org/resource/{nome}")
            entidades_para_validar.add(f"dbr:{nome}")
            
        elif prefixo == 'dbo':
            target_uris.add(f"http://dbpedia.org/ontology/{nome}")
            # Se a primeira letra for maiúscula, é uma classe e vai para a validação do FAISS!
            if nome and nome[0].isupper():
                entidades_para_validar.add(f"dbo:{nome}")
                
        elif prefixo == 'dbp':
            target_uris.add(f"http://dbpedia.org/property/{nome}")

    return list(target_uris), entidades_para_validar

def formatar_qald(caminho_qald, caminho_saida, conj_entidades_validas):
    print(f"📂 Lendo QALD-9 de: {caminho_qald}")
    
    with open(caminho_qald, 'r', encoding='utf-8') as f:
        dados = json.load(f)
        
    dataset_formatado = []
    perguntas_descartadas = 0
    
    for item in dados.get("questions", []):
        id_pergunta = item.get("id", "0")
        
        # 1. Pega a pergunta em inglês
        pergunta_texto = ""
        for lang_dict in item.get("question", []):
            if lang_dict.get("language") == "en":
                pergunta_texto = lang_dict.get("string", "")
                break
                
        # 2. Pega a query SPARQL original
        sparql_query = item.get("query", {}).get("sparql", "")
        
        # Ignorar se não tiver pergunta ou query
        if not pergunta_texto or not sparql_query:
            continue
            
        # 3. Extrai as URIs (completas para o output, curtas para validação)
        lista_target_uris, entidades_para_purga = extrair_uris_e_validadores(sparql_query)
        
        # Ignorar queries matemáticas puras sem URIs
        if not lista_target_uris:
            continue

        # 4. A PURGA: Verifica se todas as entidades exigidas existem no seu índice
        if conj_entidades_validas and not entidades_para_purga.issubset(conj_entidades_validas):
            perguntas_descartadas += 1
            print(f"   ❌ Pergunta {id_pergunta} descartada por conter entidades não mapeadas: {entidades_para_purga - conj_entidades_validas}")
            continue 
            
        # 5. Formata no padrão exato solicitado
        dataset_formatado.append({
            "id": str(id_pergunta),
            "question": pergunta_texto,
            "target_uris": lista_target_uris
        })
        
    # 6. Salva o novo arquivo
    with open(caminho_saida, 'w', encoding='utf-8') as f_out:
        json.dump(dataset_formatado, f_out, indent=4, ensure_ascii=False)
        
    print("="*50)
    print(f"✅ Conversão concluída!")
    print(f"🟢 Perguntas mantidas: {len(dataset_formatado)}")
    print(f"🔴 Perguntas purgadas: {perguntas_descartadas}")
    print(f"📁 Salvo em: {caminho_saida}")
    print("="*50)

if __name__ == "__main__":
    # Carregue o seu dicionário de entidades mapeadas
    print("Carregando URIs locais válidas para a purga...")
    try:
        with open("dbpedia_bge_mapping.json", 'r', encoding='utf-8') as f:
            lista_entidades = json.load(f)
            # Transforma em conjunto para busca ultra-rápida
            conjunto_entidades_validas = set(lista_entidades) 
    except FileNotFoundError:
        print("⚠️ Arquivo de mapping não encontrado. Rodando sem purga de entidades.")
        conjunto_entidades_validas = set()

    # Roda a conversão
    formatar_qald(
        caminho_qald="qald-9-train-multilingual.json",
        caminho_saida="qald_9_train_purgado_local.json",
        conj_entidades_validas=conjunto_entidades_validas
    )