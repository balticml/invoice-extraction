"""What the widget shows on labelled sets, read by the browser export: aggregate counts only.

    uv run python scripts/realset/score.py artifacts/mmbert-small-invoice-extraction 0.6 \
        data/real/invoiceshelf-test.jsonl data/real/ninja-test.jsonl ...

Per set: fields right and wrong among those shown (nothing for a document taken for no invoice),
and, on invoices whose page does not name the seller and the buyer, the companies listed in their
place: names and VAT numbers that are one of the two parties' or not. No text is printed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from invoice_extraction import data, review
from invoice_extraction.export import tag_with_export
from invoice_extraction.metrics import normalise


def one_of(value: str, row: data.Row, labels: tuple[str, ...]) -> bool:
    return any(
        normalise(k, value) in {normalise(k, x) for x in row["values"].get(k, [])} for k in labels
    )


def main() -> None:
    art, threshold, paths = Path(sys.argv[1]), float(sys.argv[2]), sys.argv[3:]
    for path in paths:
        rows = data.read_jsonl(Path(path))
        scored = tag_with_export(art, [r["text"] for r in rows], batch_size=8)
        n = {"fields": 0, "right": 0, "wrong": 0, "not_invoice": 0, "listed_on": 0}
        n |= {"names_right": 0, "names_wrong": 0, "vat_right": 0, "vat_wrong": 0}
        for r, (spans, conf) in zip(rows, scored, strict=True):
            n["fields"] += len(r["values"])
            if not review.is_invoice(r["text"])[0]:
                n["not_invoice"] += 1
                continue
            got = review.review(r["text"], spans, conf, threshold)
            for k, v in review.shown(got).items():
                n["right" if one_of(v, r, (k,)) else "wrong"] += 1
            firms = review.companies(got, r["text"])
            n["listed_on"] += bool(firms)
            for name, vat in firms:
                n["names_right" if one_of(name, r, ("SELLER", "BUYER")) else "names_wrong"] += 1
                if vat:
                    ok = one_of(vat, r, ("SELLER_VAT", "BUYER_VAT"))
                    n["vat_right" if ok else "vat_wrong"] += 1
        print(Path(path).stem, json.dumps(n))


if __name__ == "__main__":
    main()
