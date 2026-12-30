"""How a reading is scored: each field's value right or wrong, and whole invoices right.

A field is right when the first value the system gives for it equals the invoice's value after
normalising: amounts as numbers (whatever the separators), identifiers without spaces, dots and
dashes (a Polish NIP may be written with or without "PL"), names and dates with whitespace
collapsed and case ignored. A field the system leaves out is wrong. An invoice is right when all
its fields are.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from invoice_extraction.fields import LABELS, Span

AMOUNTS = {"NET", "VAT", "TOTAL"}
IDS = {"SELLER_VAT", "BUYER_VAT", "IBAN"}


def amount(text: str) -> Decimal | None:
    """1 234,56 / 1.234,56 / 1,234.56 / 1234.56 → 1234.56.

    The last separator before two final digits is the decimal one; without one, a whole number.
    None when there is no digit at all.
    """
    digits = re.sub(r"[^\d.,]", "", text)
    if not re.search(r"\d", digits):
        return None
    m = re.fullmatch(r"(.*?)[.,](\d{2})", digits)
    whole, frac = (m.group(1), m.group(2)) if m else (digits, "00")
    return Decimal(re.sub(r"\D", "", whole) or "0") + Decimal(frac) / 100


def normalise(label: str, text: str) -> object:
    if label in AMOUNTS:
        return amount(text)
    if label in IDS:
        v = re.sub(r"[\s.\-]", "", text).upper()
        return v[2:] if label != "IBAN" and v.startswith("PL") and len(v) == 12 else v
    return re.sub(r"\s+", " ", text).strip().casefold()


def first_values(text: str, spans: Sequence[Span]) -> dict[str, str]:
    """The first value of each field, in reading order: what a system answers for it.

    Pieces of one field with only whitespace between them are one value: a name printed on two
    lines is read whole.
    """
    out: dict[str, str] = {}
    last: dict[str, int] = {}  # where the first value of each field ends so far
    for s in sorted(spans):
        if s.label not in out:
            out[s.label], last[s.label] = text[s.start : s.end], s.end
        elif last[s.label] <= s.start and not text[last[s.label] : s.start].strip():
            out[s.label] += " " + text[s.start : s.end]
            last[s.label] = s.end
    return out


def score(rows: Sequence[dict[str, Any]], predicted: Sequence[dict[str, str]]) -> dict[str, Any]:
    """Field accuracy per label and overall, and the share of invoices read without a mistake.

    `predicted` holds one {field: value} per row. The right values are the whole values the HTML
    marked (`row["values"]`, from render.mjs), any of them (a total printed twice is one total);
    a field the invoice does not have is not scored. "fields_wrong" counts the values given that
    are wrong (a field left out is not right, but not wrong either); "invoices_clean", the
    invoices without one wrong value given.
    """
    right = dict.fromkeys(LABELS, 0)
    wrong = dict.fromkeys(LABELS, 0)
    total = dict.fromkeys(LABELS, 0)
    whole = clean = 0
    for row, got in zip(rows, predicted, strict=True):
        gold = {f: {normalise(f, v) for v in vs} for f, vs in row["values"].items()}
        ok = True
        for label, accepted in gold.items():
            total[label] += 1
            hit = label in got and normalise(label, got[label]) in accepted
            right[label] += hit
            wrong[label] += label in got and not hit
            ok &= hit
        whole += ok
        clean += not any(
            label in got and normalise(label, got[label]) not in gold[label] for label in gold
        )
    return {
        "invoices": len(rows),
        "invoices_right": whole / max(1, len(rows)),
        "fields_right": sum(right.values()) / max(1, sum(total.values())),
        "fields_wrong": sum(wrong.values()) / max(1, sum(total.values())),
        "invoices_clean": clean / max(1, len(rows)),
        "by_field": {k: right[k] / total[k] for k in LABELS if total[k]},
    }
