"""The rendered invoices: text as pdf.js reads it, with the fields' character spans.

`data/text/<split>.jsonl` comes from `invoice-generate` and `scripts/render.mjs`; each line is
{"id", "lang", "layout", "text", "spans": [[start, end, label]]}.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from invoice_extraction.fields import Span

DATA_DIR = Path("data/text")
Row = dict[str, Any]


def read_split(split: str, directory: Path = DATA_DIR) -> list[Row]:
    return read_jsonl(directory / f"{split}.jsonl")


def read_jsonl(path: Path) -> list[Row]:
    """Rows of a rendered set; a document without spans (not an invoice) gets none."""
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]
    for r in rows:
        r["spans"] = [Span(*s) for s in r.get("spans", [])]
    return rows
