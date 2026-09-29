"""Gera todas as metricas para os estudos de ablacao ja produzidos.

Cada diretorio ``resultados/ablacao_K50_*`` e associado ao dataset pelo nome.
Para cada estudo sao executados: a metrica quantitativa por estrategia e a
analise de mencoes/dificuldade baseada no gabarito.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys


RAIZ_PROJETO = Path(__file__).resolve().parent
RESULTADOS_DIR = RAIZ_PROJETO / "resultados"


def raiz_indices():
    """Mantem o lote portavel entre WSL e Windows."""
    configurada = os.environ.get("DBPEDIA_INDEX_ROOT")
    if configurada:
        return Path(configurada).expanduser()

    candidatas = [
        Path("/mnt/d/data/indexes"),
        Path("D:/data/indexes"),
        RAIZ_PROJETO / "data" / "indexes",
    ]
    return next((caminho for caminho in candidatas if caminho.exists()), candidatas[0])


INDICES_DIR = raiz_indices()

# Os caminhos refletem os datasets usados na execucao das ablacoes. O
# dicionario e usado somente pela analise de dificuldade para obter o label
# oficial das entidades, em especial os Q-nodes da Wikidata.
DATASETS = {
    "lcquad": {
        "dataset": RAIZ_PROJETO / "data" / "raw" / "lcquad-uris-test-data.json",
        "module": "src.adapters.lcquad",
        "dicionario": INDICES_DIR / "2016-04" / "dbpedia_2016_04_virtuoso_entities.json",
    },
    "qald9": {
        "dataset": RAIZ_PROJETO / "datasets" / "qald9" / "qald-9-test-multilingual.json",
        "module": "src.adapters.qald9",
        "dicionario": INDICES_DIR / "2016-10" / "dbpedia_2016_10_limpo_entities.json",
    },
    "lcquad2": {
        "dataset": RAIZ_PROJETO / "datasets" / "lcquad2" / "test_lcquad2.json",
        "module": "src.adapters.lcquad2",
        "dicionario": INDICES_DIR / "wikidata-2019" / "wikidata_2019_384_entities.json",
    },
}


def identificar_dataset(nome_diretorio):
    nome = nome_diretorio.lower()
    # lcquad2 precisa vir antes de lcquad, pois compartilham o mesmo prefixo.
    for dataset in ("lcquad2", "lcquad", "qald9"):
        if dataset in nome:
            return dataset
    return None


def descobrir_estudos(diretorios_solicitados=None):
    """Devolve a lista concreta de diretorios de ablacao a processar."""
    if diretorios_solicitados:
        diretorios = [RESULTADOS_DIR / nome for nome in diretorios_solicitados]
    else:
        diretorios = sorted(
            caminho for caminho in RESULTADOS_DIR.glob("ablacao_K50*") if caminho.is_dir()
        )

    estudos = []
    for diretorio in diretorios:
        if not diretorio.is_dir():
            print(f"Aviso: diretorio inexistente ignorado: {diretorio}")
            continue
        dataset = identificar_dataset(diretorio.name)
        if not dataset:
            print(f"Aviso: nao foi possivel identificar o dataset de: {diretorio.name}")
            continue
        estudos.append({"diretorio": diretorio, "dataset": dataset})
    return estudos


def montar_comandos(estudo):
    configuracao = DATASETS[estudo["dataset"]]
    padrao_logs = estudo["diretorio"] / "log_qualitativo_*.jsonl"
    base = [
        "--arquivos", str(padrao_logs),
        "--dataset", str(configuracao["dataset"]),
        "--dataset_module", configuracao["module"],
    ]
    return [
        [sys.executable, str(RAIZ_PROJETO / "scripts" / "gerar_metricas_lote.py"), *base],
        [
            sys.executable,
            str(RAIZ_PROJETO / "scripts" / "analisar_distancia_string_lote.py"),
            *base,
            "--dicts",
            str(configuracao["dicionario"]),
        ],
    ]


def rodar_orquestrador(estudos, executar=True, continuar_em_erro=False):
    if not estudos:
        print("Nenhum diretorio de ablacao_K50 foi encontrado em resultados.")
        return 0

    print(f"Estudos identificados: {len(estudos)}")
    for estudo in estudos:
        print(f"  - {estudo['diretorio'].name} ({estudo['dataset']})")

    falhas = 0
    for indice, estudo in enumerate(estudos, start=1):
        print("\n" + "=" * 72)
        print(f"Processando [{indice}/{len(estudos)}]: {estudo['diretorio'].name}")
        print("=" * 72)

        for nome_etapa, comando in zip(
            ("metricas", "distancia e dificuldade"), montar_comandos(estudo)
        ):
            print(f"  Etapa: {nome_etapa}")
            if not executar:
                print("    " + " ".join(comando))
                continue
            try:
                subprocess.run(comando, cwd=RAIZ_PROJETO, check=True)
            except subprocess.CalledProcessError as erro:
                falhas += 1
                print(f"Falha em {estudo['diretorio'].name} ({nome_etapa}): {erro}")
                if not continuar_em_erro:
                    return falhas

    return falhas


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Calcula metricas para todos os diretorios resultados/ablacao_K50*."
    )
    parser.add_argument(
        "--diretorios",
        nargs="+",
        help="Opcional: nomes de diretorios especificos dentro de resultados.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Lista os estudos e os comandos, sem gerar arquivos.",
    )
    parser.add_argument(
        "--continuar-em-erro",
        action="store_true",
        help="Processa os demais estudos mesmo se um deles falhar.",
    )
    argumentos = parser.parse_args()

    falhas = rodar_orquestrador(
        descobrir_estudos(argumentos.diretorios),
        executar=not argumentos.dry_run,
        continuar_em_erro=argumentos.continuar_em_erro,
    )
    raise SystemExit(1 if falhas else 0)
