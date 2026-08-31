import gzip
import json


def inspecionar_dump_wikidata(caminho_arquivo, limite_itens=3):
  print(f"Iniciando leitura incremental de: {caminho_arquivo}\n")

  itens_lidos = 0
  # gzip.open abre o arquivo compactado sem precisar descompactar para o disco
  with gzip.open(caminho_arquivo, "rt", encoding="utf-8") as f:
    for linha in f:
      linha = linha.strip()

      # O dump da Wikidata geralmente começa com '[' na primeira linha e termina com ']' na última
      if not linha or linha == "[" or linha == "]":
        continue

      # Remove a vírgula ao final da linha, padrão em arrays JSON longos
      if linha.endswith(","):
        linha = linha[:-1]

      try:
        # Tenta decodificar a linha atual como um objeto JSON independente
        entidade = json.loads(linha)
        itens_lidos += 1

        print(f"=== Entidade #{itens_lidos} ===")
        print(f"ID: {entidade.get('id')}")
        print(f"Tipo: {entidade.get('type')}")

        # Exemplo de extração de label em inglês e português (se disponível)
        labels = entidade.get("labels", {})
        if "en" in labels:
          print(f"Label (EN): {labels['en'].get('value')}")
        if "pt" in labels:
          print(f"Label (PT): {labels['pt'].get('value')}")

        print(f"Número de Claims (Declarações): {len(entidade.get('claims', {}))}")
        print("-" * 50)

        # Para após atingir o limite desejado de inspeção
        if itens_lidos >= limite_itens:
          break

      except json.JSONDecodeError:
        # Ignora linhas malformadas ou que não sejam o objeto JSON principal
        continue


# Substitua pelo caminho real do seu arquivo .json.gz
caminho_do_dump = "/mnt/d/wikidata-dump-2018-12-17.json.gz"

# Executa a função inspecionando os 3 primeiros itens
inspecionar_dump_wikidata(caminho_do_dump, limite_itens=3)