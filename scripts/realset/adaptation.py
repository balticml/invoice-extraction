"""A layout left out of training, then five examples of it: both runs scored on the same test set.

    uv run python scripts/realset/adaptation.py odoo runs/<without> runs/<with five> data/real/odoo-test.jsonl

The runs come from the same recipe (configs/mmbert-small.yaml) with the layout's training split
left out, and with five of its invoices added ten times over (configs/loto/). Both are
scored as breakdown.py scores a run, each at its own threshold; writes
results/<version>/adapt-<name>.json for invoice-report.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from breakdown import count
from invoice_extraction import data
from invoice_extraction.report import RESULTS, TABLES


def total(run: str, test: str) -> dict[str, int]:
    _, found = count(Path(run), data.read_jsonl(Path(test)))
    alls = [c for (_, field), c in found.items() if field == "ALL"]
    return {m: sum(c[i] for c in alls) for i, m in enumerate(("right", "wrong", "unsure"))}


def main() -> None:
    name, without, with5, test = sys.argv[1:5]
    invoices = sum(1 for line in Path(test).read_text("utf-8").splitlines() if line)
    doc = {"layout": name, "test": test, "test_invoices": invoices, "runs": [without, with5],
           "without": total(without, test), "with5": total(with5, test)}  # fmt: skip
    out = RESULTS / TABLES / f"adapt-{name}.json"
    out.write_text(json.dumps(doc, indent=1) + "\n", "utf-8", newline="\n")
    print(out, doc["without"], doc["with5"])


if __name__ == "__main__":
    main()
