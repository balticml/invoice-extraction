"""Fields right, wrong and "not sure" per tool and field, as the widget shows them.

    uv run python scripts/realset/breakdown.py runs/<dir> data/real/text.jsonl
    uv run python scripts/realset/breakdown.py artifacts/<export> data/real/text.jsonl <threshold>
    ... --json results/<name>.json   also writes the counts

Counts only: nothing from the documents is printed.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from invoice_extraction import data, review
from invoice_extraction.evaluate import scored_texts
from invoice_extraction.export import tag_with_export
from invoice_extraction.fields import LABELS
from invoice_extraction.files import read_json
from invoice_extraction.metrics import normalise

Counts = dict[tuple[str, str], list[int]]  # (tool, field or "ALL"): right, wrong, not sure


def count(run: Path, rows: list[data.Row], threshold: float | None = None) -> tuple[float, Counts]:
    """The threshold used and the counts; `run` is a run (its own threshold) or an export."""
    texts = [r["text"] for r in rows]
    if (run / "onnx").exists():  # an export: the int8 model and pruned tokenizer the browser runs
        if threshold is None:
            raise SystemExit("an export needs the threshold the widget ships with")
        scored = tag_with_export(run, texts)
    else:
        threshold = float(read_json(run / "eval" / "threshold.json")["threshold"])
        scored = scored_texts(run, texts)
    counts: Counts = defaultdict(lambda: [0, 0, 0])
    for r, (spans, conf) in zip(rows, scored, strict=True):
        ok, _ = review.is_invoice(r["text"])
        shown = review.shown(review.review(r["text"], spans, conf, threshold)) if ok else {}
        tool = str(r.get("tool", "-")).split()[0].lower()
        for field, forms in r["values"].items():
            gold = {normalise(field, v) for v in forms}
            k = 2 if field not in shown else (0 if normalise(field, shown[field]) in gold else 1)
            counts[(tool, field)][k] += 1
            counts[(tool, "ALL")][k] += 1
    return threshold, counts


def main() -> None:
    run, path = Path(sys.argv[1]), Path(sys.argv[2])
    given = float(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] != "--json" else None
    threshold, counts = count(run, data.read_jsonl(path), given)
    if "--json" in sys.argv:  # counts per tool and field, for results/
        out = Path(sys.argv[sys.argv.index("--json") + 1])
        table = {
            f"{t}/{f}": dict(zip(("right", "wrong", "unsure"), c, strict=True))
            for (t, f), c in counts.items()
        }
        doc = {"threshold": threshold, "set": path.as_posix(), "counts": table}
        out.write_text(json.dumps(doc, indent=1) + "\n", "utf-8", newline="\n")
    tools = sorted({t for t, _ in counts})
    print(f"threshold {threshold}; right/wrong/not sure")
    print("field".ljust(11), *(t.ljust(14) for t in tools))
    for field in [*LABELS, "ALL"]:
        cells = ("{}/{}/{}".format(*counts[(t, field)]).ljust(14) for t in tools)
        print(field.ljust(11), *cells)


if __name__ == "__main__":
    main()
