"""What review.py shows for the browser export's reading of labelled sets, for web/review.js.

    uv run python scripts/realset/parity_cases.py cases.json data/real/ninja-dev.jsonl ...
    node scripts/real-parity.mjs cases.json

`tests/fields_cases.json` compares the two on committed cases; this compares them on every
invoice of the sets given, with the spans and confidences the model really gives. The cases hold
the sets' texts: write them outside the repo.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from invoice_extraction import data, review
from invoice_extraction.export import tag_with_export

ARTIFACT = Path("artifacts/mmbert-small-invoice-extraction")
THRESHOLD = 0.6


def main() -> None:
    out, paths = Path(sys.argv[1]), sys.argv[2:]
    cases = []
    for path in paths:
        rows = data.read_jsonl(Path(path))
        scored = tag_with_export(ARTIFACT, [r["text"] for r in rows], batch_size=8)
        for r, (spans, conf) in zip(rows, scored, strict=True):
            got = review.review(r["text"], spans, conf, THRESHOLD)
            cases.append({
                "id": r["id"], "text": r["text"], "threshold": THRESHOLD,
                "spans": [[s.start, s.end, s.label] for s in spans],
                "confidence": [float(c) for c in conf],
                "want": {k: {"value": f.value, "why": f.why} for k, f in got.items()},
                "companies": [list(x) for x in review.companies(got, r["text"])],
                "is_invoice": list(review.is_invoice(r["text"])),
            })  # fmt: skip
    out.write_text(json.dumps(cases, ensure_ascii=False), "utf-8", newline="\n")
    print(f"{len(cases)} cases -> {out}")


if __name__ == "__main__":
    main()
