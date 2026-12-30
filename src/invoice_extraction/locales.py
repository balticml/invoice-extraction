"""The languages beyond the first six: how their invoices are worded and written.

One file per language in `locale_data/<lang>.json` (schema: the keys read below): the country, its
currency and VAT rates, how amounts and dates are written, line items, organisation names, the
words of `layouts.WORDS` and `compose.EXTRA`, and the words `review.is_invoice` looks for.
`invoice.py`, `layouts.py` and `compose.py` add them to their tables.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DIR = Path(__file__).with_name("locale_data")


def load() -> dict[str, dict[str, Any]]:
    return {p.stem: json.loads(p.read_text("utf-8")) for p in sorted(DIR.glob("*.json"))}


LOCALES = load()


def words(lang: str) -> dict[str, Any]:
    """`layouts.WORDS` of a language: tuples of variants, two sentences."""
    w = LOCALES[lang]["words"]
    return {k: v if isinstance(v, str) else tuple(v) for k, v in w.items()}


def extra(lang: str) -> dict[str, tuple[str, ...]]:
    return {k: tuple(v) for k, v in LOCALES[lang]["extra"].items()}
