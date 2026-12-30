import random

from invoice_extraction import rules
from invoice_extraction.fields import LABELS, Span
from invoice_extraction.invoice import LANGUAGES, make_invoice
from invoice_extraction.layouts import LAYOUTS, render_html
from invoice_extraction.metrics import first_values, score


def test_a_field_is_right_when_its_value_matches_after_normalising() -> None:
    text = "Total 1 230,00 PLN, VAT no. PL 526-025-02-74"
    row = {
        "text": text,
        "spans": [Span(6, 14, "TOTAL"), Span(28, 44, "SELLER_VAT")],
        "values": {"TOTAL": ["1 230,00"], "SELLER_VAT": ["PL 526-025-02-74"]},
    }
    s = score([row], [{"TOTAL": "1230,00", "SELLER_VAT": "5260250274"}])
    assert s["fields_right"] == 1.0
    assert s["invoices_right"] == 1.0
    s = score([row], [{"TOTAL": "1 230,01"}])
    assert s["by_field"] == {"SELLER_VAT": 0.0, "TOTAL": 0.0}


def test_an_absent_field_is_not_scored_and_a_missing_answer_is_wrong() -> None:
    row = {"text": "", "spans": [], "values": {"TOTAL": ["12,00"], "NUMBER": ["7/2026"]}}
    s = score([row], [{"TOTAL": "12.00", "BUYER_VAT": "PL5260250274"}])
    assert s["by_field"] == {"NUMBER": 0.0, "TOTAL": 1.0}
    assert s["invoices_right"] == 0.0


def test_first_values_follow_reading_order() -> None:
    assert first_values("a, b", [Span(3, 4, "NET"), Span(0, 1, "NET")]) == {"NET": "a"}
    two_lines = "Nordic Timber\nSupplies Ltd."
    spans = [Span(0, 13, "SELLER"), Span(14, 27, "SELLER")]
    assert first_values(two_lines, spans) == {"SELLER": "Nordic Timber Supplies Ltd."}


def test_rules_find_identifiers_and_sums() -> None:
    text = (
        "Seller VAT DE397299752 Buyer VAT DE920018263 Date 03.09.2025 Due 24.09.2025\n"
        "Net 5.527,94 VAT 1.041,04 Total 6.568,98 IBAN DE25 0434 8395 4862 0579 86"
    )
    got = rules.read(text)
    assert got["SELLER_VAT"] == "DE397299752"
    assert got["BUYER_VAT"] == "DE920018263"
    assert (got["NET"], got["VAT"], got["TOTAL"]) == ("5.527,94", "1.041,04", "6.568,98")
    assert (got["ISSUE_DATE"], got["DUE_DATE"]) == ("03.09.2025", "24.09.2025")
    assert got["IBAN"].startswith("DE25")


def test_every_layout_marks_every_field() -> None:
    rng = random.Random(0)
    for lang in LANGUAGES:
        for layout in LAYOUTS:
            for _ in range(5):
                inv = make_invoice(lang, rng)
                html = render_html(inv, layout, rng)
                for field in LABELS:
                    assert f'data-f="{field}"' in html, (lang, layout, field)
