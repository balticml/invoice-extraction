import json
import random
from pathlib import Path

from invoice_extraction.fields import make_iban, make_vat
from invoice_extraction.llm_invoices import given
from invoice_extraction.refill import marked, refill, usable


def invoice(seller: str, vat: str, iban: str) -> str:
    return (
        f'<p><span data-f="SELLER">{seller}</span>, VAT <span data-f="SELLER_VAT">{vat}</span></p>'
        f'<p>To <span data-f="BUYER">Nowak</span>, no. <span data-f="NUMBER">FV 12/2026</span>'
        f', <span data-f="ISSUE_DATE">12.03.2026</span></p><p>Net <span data-f="NET">100,00</span>'
        f' VAT <span data-f="VAT">23,00</span> Total <span data-f="TOTAL">123,00</span>'
        f' IBAN <span data-f="IBAN">{iban}</span></p><p>{seller}, 12 items, 123,00</p>'
    )


def test_an_invoice_counts_only_with_the_identifiers_it_was_given() -> None:
    rng = random.Random(0)
    vat, iban = make_vat("PL", rng), make_iban("PL", rng)
    values = marked(invoice("Smith &amp; Co", vat, iban))
    assert values["SELLER"] == "Smith & Co"
    assert usable(values, {"SELLER_VAT": vat, "IBAN": iban})
    bare = marked(invoice("Smith &amp; Co", vat[2:], iban))  # a NIP written without "PL"
    assert usable(bare, {"SELLER_VAT": vat, "IBAN": iban})
    other = make_vat("PL", rng)
    assert not usable(values, {"SELLER_VAT": other, "IBAN": iban})


def test_the_identifiers_of_a_committed_invoice_are_drawn_again() -> None:
    """`usable` compares an invoice with them: a changed draw order would drop the invoice."""
    lines = Path("data/llm-train/html.jsonl").read_text("utf-8").splitlines()
    row = json.loads(next(line for line in lines if '"train-en-00"' in line))
    assert usable(marked(row["html"]), given(row["id"]))


def test_a_fill_changes_names_and_numbers_but_not_amounts_or_dates() -> None:
    rng = random.Random(1)
    row = {
        "lang": "pl",
        "html": invoice("Smith &amp; Co", make_vat("PL", rng), make_iban("PL", rng)),
    }
    values = marked(row["html"])
    html = refill(row, values, rng)
    assert html is not None
    after = marked(html)
    assert after["SELLER"] != values["SELLER"]
    assert after["NUMBER"] != values["NUMBER"]
    assert [after[f] for f in ("ISSUE_DATE", "NET", "VAT", "TOTAL")] == [
        "12.03.2026",
        "100,00",
        "23,00",
        "123,00",
    ]
    assert "12 items, 123,00" in html  # the digits around a name are left alone
    assert "Smith" not in html
