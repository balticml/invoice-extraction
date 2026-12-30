"""What rules alone get from an invoice's text: the baseline the model is measured against.

    VAT numbers   every number with a VAT number's shape whose check digits hold; the first is
                  the seller's, the next different one the buyer's
    IBAN          the first IBAN whose check digits hold
    sums          the largest amount is the total; net and VAT are the two others that add up to it
    dates         numeric dates; the earliest is the issue date, the latest the due date

Company names and the invoice number have no shape a rule could find, so rules leave them out.
`combine` is the "model + rules" rows of the README: the model's reading, with a VAT number or IBAN
that fails its check digits (or is missing) replaced by the one the rules found. The widget shows
more than that (`review.py`); `web/fields.js` has `identifiers`.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable

from invoice_extraction.fields import iban_valid, vat_valid
from invoice_extraction.metrics import amount

# not inside a word, by Unicode letters and digits (as web/fields.js with the u flag)
VAT = re.compile(
    r"(?<![^\W_])(?:GB|PL|DE|FR|ES|LT|IT|PT|NL|BE|SE|DK|NO|FI|EE|CZ|SK|HU|RO|HR|SI|LV|BG|EL|ATU)?"
    r"\s?[0-9A-Z][0-9 \-]{7,15}[0-9A-Z](?:B\d{2}|\s?MVA)?(?![^\W_])"
)
IBAN = re.compile(r"(?<![^\W_])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{2,4}){3,8}(?![^\W_])")
AMOUNT = re.compile(
    r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f.,]\d{3})*[.,]\d{2}(?![\d])|(?<![\d.,])\d+[.,]\d{2}(?!\d)"
)
DATE = re.compile(r"\b(\d{4})[-./](\d{2})[-./](\d{2})\b|\b(\d{1,2})[-./](\d{1,2})[-./](\d{2,4})\b")


def valid_part(found: str, valid: Callable[[str], bool]) -> str | None:
    """The longest run of whole groups of `found` that is valid, the earliest on a tie.

    A pattern match can take in a neighbouring group ("PL61 1090 … 1234 0001" before a BIC or
    reference); only a run that passes its check digits counts.
    """
    groups = [(m.start(), m.end()) for m in re.finditer(r"\S+", found)]
    for n in range(len(groups), 0, -1):
        for a in range(len(groups) - n + 1):
            part = found[groups[a][0] : groups[a + n - 1][1]]
            if valid(part):
                return part
    return None


def _date(m: re.Match[str]) -> dt.date | None:
    try:
        if m.group(1):
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        year = int(m.group(6))
        return dt.date(year + 2000 if year < 100 else year, int(m.group(5)), int(m.group(4)))
    except ValueError:
        return None


def read(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    vats: list[str] = []
    for m in VAT.finditer(text):
        v = valid_part(m.group(0), vat_valid)
        if v and re.sub(r"\W", "", v) not in {re.sub(r"\W", "", x) for x in vats}:
            vats.append(v)
    if vats:
        out["SELLER_VAT"] = vats[0]
    if len(vats) > 1:
        out["BUYER_VAT"] = vats[1]
    iban = next(
        filter(None, (valid_part(m.group(0), iban_valid) for m in IBAN.finditer(text))), None
    )
    if iban:
        out["IBAN"] = iban
    amounts = [
        (a, m.group(0)) for m in AMOUNT.finditer(text) if (a := amount(m.group(0))) is not None
    ]
    if amounts:
        total, written = max(amounts, key=lambda x: x[0])
        out["TOTAL"] = written
        others = sorted({a for a, _ in amounts if a < total}, reverse=True)
        pair = next(((n, total - n) for n in others if total - n in others and total - n < n), None)
        if pair:
            out["NET"] = next(w for a, w in amounts if a == pair[0])
            out["VAT"] = next(w for a, w in amounts if a == pair[1])
    dates = [(d, m.group(0)) for m in DATE.finditer(text) if (d := _date(m))]
    if dates:
        out["ISSUE_DATE"] = min(dates)[1]
        if len({d for d, _ in dates}) > 1:
            out["DUE_DATE"] = max(dates)[1]
    return out


CHECKED = {"SELLER_VAT": vat_valid, "BUYER_VAT": vat_valid, "IBAN": iban_valid}


def identifiers(text: str) -> dict[str, str]:
    """The VAT numbers and IBAN the rules find (the first part of `read`)."""
    return {k: v for k, v in read(text).items() if k in CHECKED}


def combine(text: str, model: dict[str, str]) -> dict[str, str]:
    out = dict(model)
    found = identifiers(text)
    for field, valid in CHECKED.items():
        if (field not in out or not valid(out[field])) and field in found:
            out[field] = found[field]
    return out
