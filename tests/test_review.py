from __future__ import annotations

import json
from pathlib import Path

from invoice_extraction.fields import Span, vat_check
from invoice_extraction.review import checks, companies, is_invoice, proven, review

CASES = json.loads(Path(__file__).with_name("fields_cases.json").read_text(encoding="utf-8"))


def test_review_cases_match_the_code() -> None:
    """The cases web/review.test.js reads come from this code (tests/make_cases.py)."""
    for c in CASES["review"]:
        got = review(c["text"], [Span(*s) for s in c["spans"]], c["confidence"], 0.5)
        assert {k: {"value": f.value, "why": f.why} for k, f in got.items()} == c["want"]
        assert [list(x) for x in companies(got, c["text"])] == c["companies"]


def test_only_check_digits_earn_the_check_mark() -> None:
    assert [checks(c["values"]) for c in CASES["checks"]] == [c["want"] for c in CASES["checks"]]
    assert proven("SELLER_VAT", "00743110157")  # Italy's, written without "IT"
    assert proven("IBAN", "GB82 WEST 1234 5698 7654 32")
    # shown by review (a shape some country has), yet no check digit proved them
    for shape_only in ("1234567891", "CZ123456789", "BG1234567890", "ESA1234567B", "SI51234567"):
        assert vat_check(shape_only) is True
        assert not proven("BUYER_VAT", shape_only)
    assert not proven("SELLER_VAT", "5260250275")  # a NIP with a changed digit
    assert checks({"IBAN": "GB00"}) == {
        "SELLER_VAT": None,
        "BUYER_VAT": None,
        "IBAN": False,
        "sums": None,
    }


def test_invoice_and_vat_cases_match_the_code() -> None:
    assert {t: list(is_invoice(t)) for t in CASES["is_invoice"]} == CASES["is_invoice"]
    assert {v: vat_check(v) for v in CASES["vat_check"]} == CASES["vat_check"]
