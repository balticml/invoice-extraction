import json
import random
from pathlib import Path

import pytest

from invoice_extraction.fields import Span, compact, iban_valid, make_iban, make_vat, vat_valid
from invoice_extraction.metrics import amount, first_values
from invoice_extraction.rules import identifiers

CASES = json.loads(Path(__file__).with_name("fields_cases.json").read_text(encoding="utf-8"))


def test_cases_match_the_code() -> None:
    """The shared cases come from this code (tests/make_cases.py); web/fields.test.js reads them."""
    assert {v: vat_valid(v) for v in CASES["vat"]} == CASES["vat"]
    assert {v: iban_valid(v) for v in CASES["iban"]} == CASES["iban"]
    assert {v: compact(v) for v in CASES["compact"]} == CASES["compact"]
    cents = {a: None if (x := amount(a)) is None else int(x * 100) for a in CASES["cents"]}
    assert cents == CASES["cents"]
    assert {t: identifiers(t) for t in CASES["identifiers"]} == CASES["identifiers"]
    for c in CASES["first_values"]:
        assert first_values(c["text"], [Span(*s) for s in c["spans"]]) == c["want"]


def test_a_match_that_takes_in_the_next_group_is_cut_to_the_valid_part() -> None:
    iban = make_iban("PL", random.Random(1))
    grouped = " ".join(iban[k : k + 4] for k in range(0, len(iban), 4))
    assert identifiers(f"IBAN {grouped} 2026")["IBAN"] == grouped
    vat = make_vat("PL", random.Random(2))
    assert identifiers(f"NIP {vat} 12 Faktura")["SELLER_VAT"] == vat


@pytest.mark.parametrize("country", ["GB", "PL", "DE", "FR", "ES", "LT"])
def test_made_up_identifiers_pass_their_checks(country: str) -> None:
    rng = random.Random(country)
    assert all(vat_valid(make_vat(country, rng)) for _ in range(100))
    assert all(iban_valid(make_iban(country, rng)) for _ in range(100))


def test_a_changed_digit_fails() -> None:
    assert vat_valid("5260250274")  # a bare NIP counts as Polish
    assert not vat_valid("5260250275")
    assert not iban_valid("GB82 WEST 1234 5698 7654 33")


@pytest.mark.parametrize(
    ("written", "value"),
    [("1 234,56", "1234.56"), ("1.234,56", "1234.56"), ("£1,234.56", "1234.56"), ("7", "7")],
)
def test_amounts_read_whatever_the_separators(written: str, value: str) -> None:
    assert str(amount(written)) == value
