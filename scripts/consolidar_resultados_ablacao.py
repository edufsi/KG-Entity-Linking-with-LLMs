"""Consolida resultados das ablações K=50.

Uso:
    python scripts/consolidar_resultados_ablacao.py
    python scripts/consolidar_resultados_ablacao.py --resultados resultados --saida resultados/consolidado_ablacao
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
from pathlib import Path
from typing import Any

FOLDER_RE = re.compile(
    r"^ablacao_K50_(?P<dataset>qald9|lcquad2|lcquad)_(?P<extracao>com_descricao|sem_descricao)(?P<tags>.*)$",
    re.IGNORECASE,
)
METRIC_RE = re.compile(
    r"^metricas_log_qualitativo_(?P<ordem>\d+)_(?P<tipo>Base|Hibrido)_(?P<recuperacao>.+)_K50\.json$",
    re.IGNORECASE,
)

RECOVERY_LABELS = {
    "BN": "BM25 nominal",
    "BC": "BM25 com descricao",
    "FN": "FAISS nominal",
    "FC": "FAISS com descricao",
}


def infer_metadata(folder: str, metric_file: str) -> dict[str, str] | None:
    folder_match = FOLDER_RE.match(folder)
    metric_match = METRIC_RE.match(metric_file)
    if not folder_match or not metric_match:
        return None

    data = folder_match.groupdict()
    tags = data.get("tags", "").lower()
    
    # Identifica independentemente a variante e o modelo olhando para a string restante
    variant = "zero_shot" if "zero_shot" in tags else "padrao"
    model = "mistral-nemo-12b" if "mistral" in tags else "gemma3:12b"
    
    recovery_tokens = metric_match.group("recuperacao").split("-")
    recovery = "+".join(recovery_tokens)
    recovery_label = " + ".join(RECOVERY_LABELS.get(token, token) for token in recovery_tokens)
    
    return {
        "pasta": folder,
        "arquivo_metricas": metric_file,
        "dataset": data["dataset"].lower(),
        "extracao_mencao": "com descricao" if data["extracao"].lower() == "com_descricao" else "sem descricao",
        "modelo": model,
        "variante": variant,
        "tipo_recuperacao": metric_match.group("tipo").lower(),
        "recuperacao": recovery,
        "recuperacao_label": recovery_label,
        "ordem": metric_match.group("ordem"),
    }


def read_metrics(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_rows(results_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    rows: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    folders = sorted(p for p in results_dir.glob("ablacao_K50_*") if p.is_dir())
    for folder in folders:
        metric_files = sorted(folder.glob("metricas_log_qualitativo_*_K50.json"))
        if not metric_files:
            missing.append({"pasta": folder.name, "motivo": "nenhum arquivo de metricas encontrado"})
            continue
        for metric_path in metric_files:
            metadata = infer_metadata(folder.name, metric_path.name)
            if metadata is None:
                missing.append({"pasta": folder.name, "motivo": f"nome nao reconhecido: {metric_path.name}"})
                continue
            try:
                data = read_metrics(metric_path)
                macro = data.get("resultados_finais_MACRO", {})
                entities = macro.get("entidades", {})
                retrieval = macro.get("recuperacao_candidatos", {})
                row: dict[str, Any] = {
                    **metadata,
                    "total_perguntas": data.get("configuracoes_experimento", {}).get("total_perguntas_dataset", ""),
                    "perguntas_com_entidades": data.get("configuracoes_experimento", {}).get("perguntas_COM_ENTIDADES_avaliadas", ""),
                    "entidades_precision": entities.get("precision", ""),
                    "entidades_recall": entities.get("recall", ""),
                    "entidades_f1": entities.get("f1_score", ""),
                }
                for key, values in sorted(retrieval.items(), key=lambda item: int(item[0].lstrip("@"))):
                    k = key.lstrip("@")
                    row[f"recall_at_{k}"] = values.get("recall", "")
                    row[f"hit_rate_at_{k}"] = values.get("hit_rate", values.get("hit", ""))
                    row[f"precision_at_{k}"] = values.get("precision", "")
                rows.append(row)
            except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
                missing.append({"pasta": folder.name, "motivo": f"erro em {metric_path.name}: {exc}"})
    return rows, missing


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    preferred = [
        "dataset", "modelo", "variante", "extracao_mencao", "tipo_recuperacao", "recuperacao", "recuperacao_label",
        "pasta", "arquivo_metricas", "total_perguntas", "perguntas_com_entidades",
        "entidades_precision", "entidades_recall", "entidades_f1",
    ]
    dynamic = sorted({key for row in rows for key in row if key not in preferred}, key=lambda x: (x.split("_")[-1].isdigit(), x))
    fields = preferred + [key for key in dynamic if key not in preferred]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_markdown(rows: list[dict[str, Any]], path: Path, ks: list[int]) -> None:
    columns = ["dataset", "modelo", "extracao_mencao", "recuperacao", "entidades_recall", "entidades_f1"] + [f"recall_at_{k}" for k in ks]
    lines = ["# Consolidado das ablações K=50", "", "Valores de recall e F1 estão na escala `[0, 1]` conforme os arquivos JSON.", "", "| " + " | ".join(columns) + " |", "|" + "|".join(["---"] * len(columns)) + "|"]
    for row in rows:
        values = [str(row.get(column, "")) for column in columns]
        lines.append("| " + " | ".join(values) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_html(rows: list[dict[str, Any]], path: Path, ks: list[int]) -> None:
    """Gera HTML agrupado por dataset, modelo e estratégia de extração."""
    group_columns = ["dataset", "modelo", "extracao_mencao"]
    columns = ["variante", "tipo_recuperacao", "recuperacao", "recuperacao_label", "entidades_recall", "entidades_f1"] + [f"recall_at_{k}" for k in ks]
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = tuple(str(row.get(column, "")) for column in group_columns)
        groups.setdefault(key, []).append(row)

    def numeric(row: dict[str, Any], column: str) -> float | None:
        try:
            return float(row.get(column, ""))
        except (TypeError, ValueError):
            return None

    head = "".join(f"<th>{html.escape(c)}</th>" for c in columns)
    sections: list[str] = []
    score_columns = ["entidades_recall", "entidades_f1"] + [f"recall_at_{k}" for k in ks]
    for group_key in sorted(groups):
        group_rows = sorted(groups[group_key], key=lambda row: (str(row.get("recuperacao", "")), str(row.get("variante", ""))))
        best_by_column = {
            column: max((numeric(row, column) for row in group_rows if numeric(row, column) is not None), default=None)
            for column in score_columns
        }
        group_title = " | ".join(f"{column}: {value}" for column, value in zip(group_columns, group_key))
        body_rows = []
        for row in group_rows:
            cells = []
            for column in columns:
                value = row.get(column, "")
                current = numeric(row, column)
                class_name = " class=\"best\"" if column in best_by_column and current is not None and current == best_by_column[column] else ""
                cells.append(f"<td{class_name}>{html.escape(str(value))}</td>")
            body_rows.append("<tr>" + "".join(cells) + "</tr>")
        sections.append(f"<section><h2>{html.escape(group_title)}</h2><table><thead><tr>{head}</tr></thead><tbody>{''.join(body_rows)}</tbody></table></section>")

    content = f"""<!doctype html>
<html lang=\"pt-BR\"><head><meta charset=\"utf-8\"><title>Consolidado ablações K=50</title>
<style>
body{{font-family:Arial,sans-serif;margin:24px;background:#fafafa;color:#222}}
section{{margin:0 0 30px;background:white;padding:14px;border:1px solid #ddd;border-radius:6px;overflow-x:auto}}
h1{{margin-bottom:6px}}h2{{font-size:16px;margin:0 0 10px;color:#333}}
table{{border-collapse:collapse;font-size:13px;width:100%}}th,td{{border:1px solid #ccc;padding:6px 8px;white-space:nowrap;text-align:center}}
th{{background:#eee;position:sticky;top:0;z-index:1}}td:first-child,td:nth-child(2),td:nth-child(3){{text-align:left}}
tr:nth-child(even){{background:#f8f8f8}}.best{{font-weight:bold;background:#fff2a8;color:#000}}.legend{{font-size:13px;margin-bottom:18px}}
</style></head><body><h1>Consolidado das ablações K=50</h1>
<p class=\"legend\">{len(rows)} configurações encontradas. <strong>Amarelo</strong> indica o maior valor da coluna dentro do respectivo agrupamento.</p>
{''.join(sections)}</body></html>"""
    path.write_text(content, encoding="utf-8")


def write_missing(missing: list[dict[str, str]], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["pasta", "motivo"])
        writer.writeheader()
        writer.writerows(missing)


def make_plots(rows: list[dict[str, Any]], output_dir: Path, ks: list[int]) -> None:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("Aviso: matplotlib nao instalado; graficos nao foram gerados.")
        return
    for dataset in sorted({row["dataset"] for row in rows}):
        subset = [row for row in rows if row["dataset"] == dataset]
        if not subset:
            continue
        plt.figure(figsize=(13, 7))
        for row in subset:
            ys = [row.get(f"recall_at_{k}") for k in ks]
            if any(value in (None, "") for value in ys):
                continue
            label = f"{row['modelo']} | {row['extracao_mencao']} | {row['recuperacao']}"
            plt.plot(ks, ys, marker="o", linewidth=1.5, label=label)
        plt.title(f"Recall@K - {dataset}")
        plt.xlabel("K")
        plt.ylabel("Recall")
        plt.xticks(ks)
        plt.ylim(0, 1.05)
        plt.grid(True, linestyle="--", alpha=.35)
        plt.legend(fontsize=7, bbox_to_anchor=(1.02, 1), loc="upper left")
        plt.tight_layout()
        plt.savefig(output_dir / f"recall_at_k_{dataset}.png", dpi=180)
        plt.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Consolida metricas das pastas ablacao_K50_*")
    parser.add_argument("--resultados", default="resultados")
    parser.add_argument("--saida", default="resultados/consolidado_ablacao_k50")
    parser.add_argument("--ks", default="1,3,10,50")
    args = parser.parse_args()
    results_dir = Path(args.resultados)
    output_dir = Path(args.saida)
    output_dir.mkdir(parents=True, exist_ok=True)
    ks = [int(value) for value in args.ks.split(",") if value.strip()]
    rows, missing = build_rows(results_dir)
    write_csv(rows, output_dir / "resultados_ablacao_k50.csv")
    write_markdown(rows, output_dir / "resultados_ablacao_k50.md", ks)
    write_html(rows, output_dir / "resultados_ablacao_k50.html", ks)
    write_missing(missing, output_dir / "pastas_sem_metricas.csv")
    make_plots(rows, output_dir, ks)
    print(f"Configuracoes consolidadas: {len(rows)}")
    print(f"Pastas/arquivos pendentes ou invalidos: {len(missing)}")
    print(f"Saida: {output_dir.resolve()}")


if __name__ == "__main__":
    main()

