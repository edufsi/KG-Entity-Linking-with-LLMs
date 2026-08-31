import json
import os
import re
import time
import requests


def resgatar_entidades_faltantes(arquivo_relatorio, arquivo_patch_saida):
  print(f"Lendo relatório de falhas em: {arquivo_relatorio}")

  if not os.path.exists(arquivo_relatorio) or os.path.getsize(
      arquivo_relatorio
  ) == 0:
    print(f"Erro: O arquivo '{arquivo_relatorio}' está vazio ou não existe.")
    return

  try:
    with open(arquivo_relatorio, "r", encoding="utf-8") as f:
      relatorio = json.load(f)
  except json.JSONDecodeError as e:
    print(f"Erro ao ler o JSON do relatório: {e}")
    return

  qids_faltantes = set()
  for falha in relatorio.get("falhas_para_resgatar", []):
    uri = falha.get("uri")
    if uri:
      qid = uri.split("/")[-1]
      qids_faltantes.add(qid)

  print(f"Total de entidades únicas a resgatar via API: {len(qids_faltantes)}")

  if not qids_faltantes:
    print("Nenhuma entidade faltante para resgatar.")
    return

  entidades_resgatadas = {}
  qids_lista = list(qids_faltantes)
  tamanho_lote = 50
  total_lotes = (len(qids_lista) // tamanho_lote) + 1

  for i in range(0, len(qids_lista), tamanho_lote):
    lote = qids_lista[i : i + tamanho_lote]
    ids_param = "|".join(lote)

    url = (
        "https://www.wikidata.org/w/api.php?action=wbgetentities&ids="
        f"{ids_param}&format=json&props=labels|descriptions&languages=en"
    )

    num_lote = (i // tamanho_lote) + 1
    print(f"Buscando lote {num_lote} de {total_lotes}...")

    tentativas = 3
    sucesso = False

    # Tenta até 3 vezes caso a API da Wikidata dê instabilidade temporária
    for tentativa in range(tentativas):
      try:
        # User-Agent customizado é obrigatório pela política da Wikimedia para evitar bloqueios
        headers = {"User-Agent": "LCQuAD2-EntityRescuer/1.0 (Research Script)"}
        resposta = requests.get(url, headers=headers, timeout=15)

        # Verifica se a resposta foi bem-sucedida (Status 200)
        if resposta.status_code != 200:
          print(
              f"  [Aviso] Servidor retornou status HTTP"
              f" {resposta.status_code}. Tentativa {tentativa + 1} de"
              f" {tentativas}."
          )
          time.sleep(2)
          continue

        dados = resposta.json()
        sucesso = True

        for qid in lote:
          entidade_dados = dados.get("entities", {}).get(qid, {})

          if "missing" in entidade_dados:
            continue

          nome = entidade_dados.get("labels", {}).get("en", {}).get("value")
          if not nome:
            continue

          desc_completa = (
              entidade_dados.get("descriptions", {})
              .get("en", {})
              .get("value", "")
          )

          if desc_completa:
            sentencas = re.split(r"(?<=[.!?])\s+", desc_completa)
            desc_final = (
                " ".join(sentencas[:2]) if len(sentencas) > 2 else desc_completa
            )
          else:
            desc_final = ""

          entidades_resgatadas[qid] = {"name": nome, "description": desc_final}

        break  # Sai do loop de tentativas se deu tudo certo

      except requests.exceptions.RequestException as e:
        print(
            f"  [Erro de Rede] {e}. Tentativa {tentativa + 1} de"
            f" {tentativas}."
        )
        time.sleep(2)
      except json.JSONDecodeError:
        print(
            f"  [Erro da API] Resposta inválida (não-JSON). Tentativa"
            f" {tentativa + 1} de {tentativas}."
        )
        time.sleep(3)

    if not sucesso:
      print(
          f"  [Falha] O lote {num_lote} falhou após {tentativas} tentativas."
          " Pulando..."
      )

    # Pausa de 2 segundos entre os lotes para respeitar os limites da API
    time.sleep(2)

  with open(arquivo_patch_saida, "w", encoding="utf-8") as f:
    json.dump(entidades_resgatadas, f, indent=2, ensure_ascii=False)

  print(
      "\nResgate concluído! "
      f"{len(entidades_resgatadas)} entidades salvas em {arquivo_patch_saida}"
  )

# Exemplo de execução:
resgatar_entidades_faltantes('relatorio_lcquad2_unificado.json', 'entidades_patch_lcquad2_unificado.json')