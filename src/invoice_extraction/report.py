"""README tables from the files in `results/`; nothing in them is typed by hand.

    invoice-report
    invoice-report --run runs/<dir> --baseline runs/<baseline dir> --artifact artifacts/<export>
    invoice-report --published artifacts/<export>

Rewrites the block between `<!-- RESULTS:BEGIN -->` and `<!-- RESULTS:END -->` in README.md from
`results/` alone (committed: `runs/` and `artifacts/` are not). Every table is the model of
`results/<TABLES>/`, the last one scored set by set and against the LLM baseline, and its title
says so; the published export (`results/export.json`) is a row of the last table. `--run` copies
a run's files into `results/<TABLES>/` first, `--published` an export's into `results/`.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.fields import LABELS
from invoice_extraction.files import read_json

README = Path("README.md")
RESULTS = Path("results")
TABLES = "v1.1"  # the model the tables describe
BLOCK = re.compile(r"(<!-- RESULTS:BEGIN -->\n).*?(<!-- RESULTS:END -->)", re.S)


def pct(x: float) -> str:
    return f"{100 * x:.1f}"


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def collect(run: Path, baseline: Path, artifact: Path) -> None:
    out = RESULTS / TABLES
    out.mkdir(parents=True, exist_ok=True)
    for name in ("llm", "test"):
        shutil.copy(run / "eval" / f"{name}.json", out / f"eval-{name}.json")
        shutil.copy(baseline / "eval" / f"{name}.json", out / f"baseline-{name}.json")
    shutil.copy(run / "summary.json", out / "run.json")
    shutil.copy(artifact / "export.json", out / "export.json")


def systems(name: str) -> list[tuple[str, dict[str, Any], str]]:
    """(system, score, time per invoice) for one test set."""
    ev = read_json(RESULTS / TABLES / f"eval-{name}.json")
    base = read_json(RESULTS / TABLES / f"baseline-{name}.json")
    llm = next(k for k in base if k != "median_ms")
    e = read_json(RESULTS / TABLES / "export.json")
    cpu = f"{e['latency_ms_cpu_4_threads']:.0f} ms, CPU"
    out = [
        ("rules alone", ev["rules"], ""),
        (f"{llm} (Ollama), asked for JSON", base[llm], f"{base['median_ms']:,} ms, GPU"),
        ("model, PyTorch", ev["model"], ""),
        ("model + rules, PyTorch", ev["model+rules"], ""),
    ]
    if name == "llm":
        out.append(
            ("model + rules, int8 in the browser", e["tokenizer"]["score_pruned_with_rules"], cpu)
        )
    return out


def overview(name: str, title: str) -> list[str]:
    head = ["system", "invoices", "fields right", "invoices right", "time per invoice"]
    rows = [[s, str(r["invoices"]), pct(r["fields_right"]), pct(r["invoices_right"]), t]
             for s, r, t in systems(name)]  # fmt: skip
    return [f"**{TABLES}: {title}**", "", table(head, rows), ""]


def by_field() -> list[str]:
    picked = [systems("llm")[i] for i in (0, 1, -1)]
    head = ["field", *(s for s, _, _ in picked)]
    rows = [[label] + [pct(r["by_field"][label]) for _, r, _ in picked] for label in LABELS]
    title = f"**{TABLES}: each field, LLM-written invoices (% right)**"
    return [title, "", table(head, rows), ""]


def browser() -> list[str]:
    head = ["export", "vocabulary", "int8 model", "tokenizer", "same spans as fp32 (int8)"]
    head += ["fields right", "invoices right", "ORT CPU per invoice"]
    rows = []
    for label, path in (
        (TABLES, RESULTS / TABLES / "export.json"),
        ("published", RESULTS / "export.json"),
    ):
        e = read_json(path)
        s = e["tokenizer"]["score_pruned_with_rules"]
        rows.append(
            [
                label,
                f"{e['vocab'][1]:,} of {e['vocab'][0]:,}",
                f"{e['size_mb']['model_quantized.onnx']} MB",
                f"{e['tokenizer']['bytes'][1] / 1e6:.1f} MB",
                f"{e['parity']['model_quantized.onnx']['same_spans']} of {e['parity']['n']}",
                pct(s["fields_right"]),
                pct(s["invoices_right"]),
                f"{e['latency_ms_cpu_4_threads']:.0f} ms",
            ]
        )
    title = "**Browser artifacts, LLM-written invoices, model + rules (`rules.combine`)**"
    return [title, "", table(head, rows)]


TOOLS = {
    "dolibarr": "Dolibarr",
    "odoo": "Odoo",
    "fakturownia": "Fakturownia",
    "ferd": "ZUGFeRD samples (FeRD)",
    "mustang": "Mustang",
}


def cells(c: dict[str, int]) -> list[str]:
    n = sum(c.values())
    return [
        f"{c['right']} ({pct(c['right'] / n)})",
        f"{c['wrong']} ({pct(c['wrong'] / n)})",
        str(c["unsure"]),
    ]


def real() -> list[str]:
    """The browser artifact on PDFs from invoicing tools: seen layouts and ones it never saw."""
    found = read_json(RESULTS / TABLES / "real-shipped.json")["counts"]
    head = ["layout", "trained on it", "fields", "right", "wrong, shown", "not sure"]
    seen = {"dolibarr": "yes (other companies)", "odoo": "yes (other companies)"}
    rows = []
    for tool, label in TOOLS.items():
        c = found[f"{tool}/ALL"]
        rows.append([label, seen.get(tool, "no"), str(sum(c.values())), *cells(c)])
    title = (
        f"**{TABLES}: PDFs from invoicing tools, int8 in the browser, as the widget showed them**"
    )
    return [title, "", table(head, rows), ""]


def adaptation() -> list[str]:
    """A layout left out of training, then the same recipe trained with five examples of it."""
    rows = []
    for name, label in (
        ("ferd", "ZUGFeRD samples (FeRD)"),
        ("fakturownia", "Fakturownia"),
        ("odoo", "Odoo"),
        ("dolibarr", "Dolibarr"),
    ):
        r = read_json(RESULTS / TABLES / f"adapt-{name}.json")
        for key, when in (("without", "without it"), ("with5", "with 5 examples")):
            rows.append([label, when, str(r["test_invoices"]), *cells(r[key])])
    head = ["layout left out", "training", "test invoices", "right", "wrong, shown", "not sure"]
    title = f"**{TABLES}: a layout it never saw, then five examples of it (PyTorch)**"
    return [title, "", table(head, rows), ""]


def render() -> str:
    lines = real()
    lines += adaptation()
    lines += overview("llm", "LLM-written invoices, checked by hand")
    lines += by_field()
    lines += overview("test", "invoices from the generator, a seed of their own")
    lines += browser()
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("--run", type=Path, help=f"with --baseline and --artifact: results/{TABLES}/")
    p.add_argument("--baseline", type=Path)
    p.add_argument("--artifact", type=Path)
    p.add_argument("--published", type=Path, help="the published export: results/export.json")
    a = p.parse_args(argv)
    if a.run:
        collect(a.run, a.baseline, a.artifact)
    if a.published:
        shutil.copy(a.published / "export.json", RESULTS / "export.json")
    text = README.read_text(encoding="utf-8")
    if not BLOCK.search(text):
        raise SystemExit("README.md has no RESULTS block")
    block = render()
    README.write_text(
        BLOCK.sub(lambda m: m.group(1) + block + m.group(2), text), encoding="utf-8", newline="\n"
    )
    print(block)


if __name__ == "__main__":
    main()
