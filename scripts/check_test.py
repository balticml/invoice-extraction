"""Show the LLM-written test invoices for checking by hand: text, marked fields and warnings.

    uv run python scripts/check_test.py [id ...]

For each invoice: the identifiers the LLM was given, the text pdf.js reads, every field as the
HTML marks it and as the rendered text has it, and warnings: a field not marked, a field marked
in the HTML that the text does not show, check digits that fail, net + VAT that is not the total.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

from invoice_extraction.cli import prepare_console
from invoice_extraction.fields import LABELS, iban_valid, vat_valid
from invoice_extraction.llm_invoices import given
from invoice_extraction.metrics import amount


def read(path: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text("utf-8").splitlines()]


prepare_console()
html = {r["id"]: r["html"] for r in read("data/test/html.jsonl")}
text = {r["id"]: r for r in read("data/test/text.jsonl")}

for row_id in sys.argv[1:] or sorted(text):
    row = text[row_id]
    marked: dict[str, list[str]] = {}
    for m in re.finditer(r'<span data-f="([A-Z_]+)">(.*?)</span>', html[row_id], re.S):
        marked.setdefault(m.group(1), []).append(re.sub(r"<[^>]+>", "", m.group(2)).strip())
    found: dict[str, list[str]] = {}
    for s, e, f in row["spans"]:
        found.setdefault(f, []).append(row["text"][s:e])
    print(f"===== {row_id}   given: {given(row_id)}")
    print(row["text"])
    print("----- fields (html | text)")
    warnings = []
    for f in LABELS:
        print(f"  {f:11} {marked.get(f)} | {found.get(f)}")
        if f not in marked:
            warnings.append(f"{f} not marked")
        elif f not in found:
            warnings.append(f"{f} marked but not in the text")
    for f in ("SELLER_VAT", "BUYER_VAT"):
        if f in marked and not vat_valid(marked[f][0]):
            warnings.append(f"{f} check digits fail")
    if "IBAN" in marked and not iban_valid(marked["IBAN"][0]):
        warnings.append("IBAN check digits fail")
    net, vat, total = (
        amount(marked[f][0]) if f in marked else None for f in ("NET", "VAT", "TOTAL")
    )
    if net is not None and vat is not None and total is not None and net + vat != total:
        warnings.append(f"net + VAT != total: {[net, vat, total]}")
    print("----- warnings:", "; ".join(warnings) or "none")
    print()
