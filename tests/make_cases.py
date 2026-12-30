"""Write the cases Python and the widget must agree on: tests/words_cases.json, fields_cases.json.

    uv run python tests/make_cases.py

Words: how texts split into words and windows. Fields: identifiers, amounts, check marks,
documents that are not invoices and what `review` shows for the checked test invoices and the
first of `data/text/tools-validation.jsonl` (scripts/realset/label.py --train).
"""

import json
import random
from pathlib import Path
from typing import Any

from invoice_extraction import words
from invoice_extraction.data import read_split
from invoice_extraction.fields import (
    Span,
    compact,
    iban_valid,
    make_iban,
    make_vat,
    vat_check,
    vat_valid,
)  # fmt: skip
from invoice_extraction.locales import LOCALES
from invoice_extraction.metrics import amount, first_values
from invoice_extraction.review import checks, companies, is_invoice, review
from invoice_extraction.rules import identifiers

TEXTS = ["Jan Kowalski, ul. Długa 5/3\n80-001 Gdańsk", "jan.k@example.com",
         "  Zażółć  gęślą_jaźń! ", "Straße 12a\u2014Köln", "x", ""]  # fmt: skip
WINDOWS = [([1] * 10, 4, 1), ([3, 1, 1, 5, 1], 5, 2), ([9, 1], 4, 1), ([], 4, 1)]
words_cases = {
    "split": [
        {"text": t, "words": [list(w) for w in words.split(t)],
         "pieces": words.pieces(t, words.split(t))}
        for t in TEXTS
    ],
    "windows": [
        {"n_tokens": n, "budget": budget, "overlap": overlap,
         "windows": [list(w) for w in words.windows(n, budget, overlap)]}
        for n, budget, overlap in WINDOWS
    ],
}  # fmt: skip
Path(__file__).with_name("words_cases.json").write_text(
    json.dumps(words_cases, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
)

rng = random.Random(0)
COUNTRIES = ("GB", "PL", "DE", "FR", "ES", "LT", "IT", "PT", "NL", "BE", "SE", "DK", "NO", "FI",
             "EE", "CZ", "SK", "HU", "RO", "HR", "SI", "LV", "BG", "GR", "AT")  # fmt: skip
vats = [make_vat(c, rng) for c in COUNTRIES for _ in range(5)]
vats += [v[:-1] + str((int(v[-1]) + 1) % 10) for v in vats if v[-1].isdigit()][:12]  # broken
vats += ["526-025-02-74", "PL 526 025 02 74", "DE 123", "FR12345678901", "1234567890", "ES",
         "00743110157", "13585628", "CHE-123.456.789", "974 760 673 MVA", "NO974760673MVA",
         "123456789012", "ATU13585627", "NL004495445B01", "RO14399840"]  # fmt: skip
ibans = [make_iban(c, rng) for c in (*COUNTRIES, "UA") if c != "GR" for _ in range(2)]
ibans += [" ".join(i[k : k + 4] for k in range(0, len(i), 4)) for i in ibans[:6]]
ibans += [i[:-1] + str((int(i[-1]) + 1) % 10) for i in ibans[:6]] + ["GB00", "PL12 3456"]
amounts = ["1 234,56", "1.234,56", "1,234.56", "1234.56", "£1,035.00", "12 345,00 zł", "7", "0,99",
           "1\u00a0068,99", "2\u202f583,51", "1000"]  # fmt: skip
grouped = " ".join(ibans[1][k : k + 4] for k in range(0, len(ibans[1]), 4))
# a pattern match that takes in the group after the number (a reference, a BIC, a line amount)
swallowed = [
    f"IBAN: {grouped} 2024",
    f"NIP {vats[5]} 12 Faktura",
    f"VAT {vats[0]} 0001, buyer {vats[10]}",
    f"Konto {ibans[0]} BIC NWBKGB2L",
]
# fields printed in pieces: a name over two lines, and a later second mention that stays out
pieces = [
    ("Nordic Timber\nSupplies Ltd.\nTotal 12,00 ... 12,00", [(0, 13, "SELLER"), (14, 27, "SELLER"),
     (34, 39, "TOTAL"), (44, 49, "TOTAL")]),
    ("A, B", [(0, 1, "BUYER"), (3, 4, "BUYER")]),
]  # fmt: skip


def at(text: str, piece: str, label: str, nth: int = 0) -> tuple[int, int, str]:
    """The span of the nth occurrence of `piece` in `text`."""
    start = -1
    for _ in range(nth + 1):
        start = text.index(piece, start + 1)
    return (start, start + len(piece), label)


pl_iban = make_iban("PL", rng)
nip_a, nip_b = make_vat("PL", rng), make_vat("PL", rng)
traps = [
    # an amount cut at its thousands space, a date read as "r", an IBAN without its country code
    (t := f"Faktura VAT nr FV/7/2026 z dnia 12.03.2026 r.\nRazem netto 15 960,00 VAT 23% 3 670,80\n"
     f"Do zapłaty 19 630,80\nKonto: {pl_iban[2:4]} "
     + " ".join(pl_iban[k : k + 4] for k in range(4, 28, 4)),
     [at(t, "960,00", "NET"), at(t, "3 670,80", "VAT"), at(t, "19 630,80", "TOTAL"),
      at(t, "r.", "ISSUE_DATE"), at(t, "FV/7/2026", "NUMBER"),
      at(t, pl_iban[2:4] + " " + pl_iban[4:8], "IBAN")]),
    # the same company as seller and buyer, the issue date read as the invoice number, sums that
    # do not add up
    (t := f"Invoice 12.03.2026 of 12.03.2026\nSeller: Mills Ltd VAT {nip_a}\n"
     f"Buyer: Mills Ltd VAT {nip_b}\nNet 100.00 VAT 23.00 Total 124.00",
     [at(t, "12.03.2026", "NUMBER"), at(t, "12.03.2026", "ISSUE_DATE", 1),
      at(t, "Mills Ltd", "SELLER"), at(t, "Mills Ltd", "BUYER", 1),
      at(t, nip_a, "SELLER_VAT"), at(t, nip_b, "BUYER_VAT"), at(t, "100.00", "NET"),
      at(t, "23.00", "VAT"), at(t, "124.00", "TOTAL")]),
    # the total at the top marked as the net; a name cut at a line and printed whole below; the
    # two VAT numbers given to the wrong companies (each sits under the other's name)
    (t := f"Zorbach Stiffel\nInvoice\nAmount due 1,230.00\nTo From\nHecker GmbH\n{nip_a}\n"
     f"Zorbach Stiffel GmbH\n{nip_b}\nNet 1,000.00\nVAT 230.00\nTotal 1,230.00",
     [at(t, "Zorbach Stiffel", "SELLER"), at(t, "1,230.00", "NET"), at(t, "Hecker GmbH", "BUYER"),
      at(t, nip_a, "SELLER_VAT"), at(t, "Zorbach Stiffel GmbH", "SELLER"),
      at(t, nip_b, "BUYER_VAT"), at(t, "1,000.00", "NET"), at(t, "230.00", "VAT", 1),
      at(t, "1,230.00", "TOTAL", 1)]),
    # roles: a row of headings over the blocks says the model swapped them (and their numbers)
    (t := f"Invoice 7\nTo From Details\nAlpha Ltd\n{nip_a}\nBeta GmbH\n{nip_b}\nVAT 23%",
     [at(t, "Alpha Ltd", "SELLER"), at(t, nip_a, "SELLER_VAT"), at(t, "Beta GmbH", "BUYER"),
      at(t, nip_b, "BUYER_VAT")]),
    # a heading on the line above each name, in Polish: swapped
    (t := "Faktura VAT 7\nNabywca\nAlpha sp. z o.o.\nSprzedawca:\nBeta S.A.\nVAT 23%",
     [at(t, "Alpha sp. z o.o.", "SELLER"), at(t, "Beta S.A.", "BUYER")]),
    # a heading says one of them is the other: not known; no heading at all: not known
    (t := "Invoice 7\nBuyer: Alpha Ltd\nBeta GmbH\nVAT 20%",
     [at(t, "Alpha Ltd", "SELLER"), at(t, "Beta GmbH", "BUYER")]),
    (t := "Invoice 7\nAlpha Ltd\nBeta GmbH\nVAT 20%",
     [at(t, "Alpha Ltd", "SELLER"), at(t, "Beta GmbH", "BUYER")]),
    # a name read without its first word after "Name:"; companies listed in the order printed
    (t := "Rechnung 7\nVerkäufer\nName: Lieferant GmbH\nKäufer\nName: Kunden AG Mitte\nMwSt 19%",
     [at(t, "Lieferant GmbH", "BUYER"), at(t, "AG Mitte", "SELLER")]),
    (t := "Rechnung 7\nName: Kunden AG Mitte\nLieferant GmbH\nUSt-IdNr: DE 123\nMwSt 19%",
     [at(t, "Lieferant GmbH", "SELLER"), at(t, "AG Mitte", "BUYER")]),
    # a name in the logo and again as a heading beside it, read as one
    (t := "Rechnung 7\nMetz AG Metz AG\nVerkäufer: Metz AG\nKäufer: Kunden AG\nMwSt 19%",
     [at(t, "Metz AG Metz AG", "SELLER"), at(t, "Kunden AG", "BUYER")]),
    # a name cut and then whole, read as one; the buyer under "Bill to," and under a heading that
    # shares its line with the other column
    (t := "Babak, Shelest And Babak, Shelest and Orlik\nInvoice 7\nBill to,\nKunden AG\nVAT 20%",
     [at(t, "Babak, Shelest And Babak, Shelest and Orlik", "SELLER"), at(t, "Kunden AG", "BUYER")]),
    (t := "Alpha Ltd\nFaktura 7\nWystawiono dla Numer faktury 7\nBeta S.A.\nVAT 23%",
     [at(t, "Alpha Ltd", "SELLER"), at(t, "Beta S.A.", "BUYER")]),
    # a row of headings is not one company's heading: who is who stays open
    (t := "Invoice 7\nFROM: TO:\nAlpha Ltd Details\nBeta GmbH\nVAT 20%",
     [at(t, "Alpha Ltd", "SELLER"), at(t, "Beta GmbH", "BUYER")]),
    # a line's amount read as the net, the VAT not read: the pair that adds up to the total
    (t := "Invoice 7\n1 Chair 5 439,65 2.198,25\nSubtotal 2.762,78\nVAT 24% 663,07\nTotal 3.425,85",
     [at(t, "439,65", "NET"), at(t, "3.425,85", "TOTAL")]),
    # net and VAT read, the total printed: found; net and total with nothing that adds up: neither
    (t := "Invoice 7\nNet 100,00\nVAT 23,00\nTo pay 123,00",
     [at(t, "100,00", "NET"), at(t, "23,00", "VAT")]),
    (t := "Invoice 7\nNet 100,00\nVAT 23%\nTo pay 125,00",
     [at(t, "100,00", "NET"), at(t, "125,00", "TOTAL")]),
    # VAT numbers: a role word on the number's own line beats the name above it (columns read
    # line by line); the seller's in the footer; two side by side with one read: not shown
    (t := f"Rechnung 7\nKäufer: Beta eG\nVerkäufer: USt-IdNr: {nip_a}\nAlpha GmbH\n"
     f"Hauptweg 8 USt-IdNr. Kunde: {nip_b}\nMwSt 19%",
     [at(t, "Beta eG", "BUYER"), at(t, "Alpha GmbH", "SELLER"), at(t, nip_a, "SELLER_VAT"),
      at(t, nip_b, "BUYER_VAT")]),
    (t := f"Alpha GmbH Rechnung 7\nAn Von\nBeta AG\nAlpha GmbH\nUSt-IdNr.: {nip_b}\n"
     f"Netto 100,00\nUSt. 19,00\nBrutto 119,00\nIBAN\nUSt-IdNr.: {nip_a} 1 / 1",
     [at(t, "Alpha GmbH", "SELLER"), at(t, "Beta AG", "BUYER"), at(t, nip_b, "SELLER_VAT"),
      at(t, nip_a, "BUYER_VAT"), at(t, "100,00", "NET"), at(t, "19,00", "VAT"),
      at(t, "119,00", "TOTAL")]),
    (t := f"Alpha A/S Invoice 7\nBill to,\nBeta A/S\nCVR-nr.: PL{nip_a} Denmark\n"
     f"Tax-ID: PL{nip_b}\nVAT 25%",
     [at(t, "Alpha A/S", "SELLER"), at(t, "Beta A/S", "BUYER"), at(t, f"PL{nip_a}", "BUYER_VAT")]),
    # the net alone: the one VAT and total on the page that add up with it; two pairs: neither
    (t := "Invoice 7\n1 Chair 5 714,25 3 571,25\nSubtotal 5 589,92\nVAT 23% 1 285,68\n"
     "Total 6 875,60",
     [at(t, "5 589,92", "NET")]),
    (t := "Invoice 7\nSubtotal 100,00\nVAT 23,00 Total 123,00\nor VAT 8,00 Total 108,00",
     [at(t, "100,00", "NET")]),
    # an IBAN read without its country code where the page prints it whole
    (t := f"Invoice 7\nIBAN: {pl_iban[:2]}{pl_iban[2:4]} "
     + " ".join(pl_iban[k : k + 4] for k in range(4, 28, 4)) + "\nVAT 23%",
     [at(t, pl_iban[4:8] + " " + pl_iban[8:12], "IBAN")]),
]  # fmt: skip
cycle = (0.99, 0.62, 0.97, 0.41, 0.88)  # some fields below the 0.5 used here, some above
review_cases: list[dict[str, Any]] = []
for t, sp in traps:
    review_cases.append(
        {"text": t, "spans": sp, "confidence": [0.9 + i / 100 for i in range(len(sp))]}
    )
for r in read_split("text", Path("data/test")) + read_split("tools-validation")[:24]:
    conf = [cycle[i % 5] for i in range(len(r["spans"]))]
    review_cases.append({"text": r["text"], "spans": r["spans"], "confidence": conf})
for c in review_cases:
    got = review(c["text"], [Span(*s) for s in c["spans"]], c["confidence"], 0.5)
    c["want"] = {k: {"value": f.value, "why": f.why} for k, f in got.items()}
    c["companies"] = [list(x) for x in companies(got, c["text"])]
not_invoices = [
    "RACHUNEK do umowy zlecenia nr 3/2026\nZleceniodawca: Mills Sp. z o.o.\n"
    "Kwota brutto 4 000,00 zł\nZaliczka na podatek dochodowy 480,00 zł\nDo wypłaty 3 520,00 zł",
    "Kassenbon\nBäckerei Lind\n2 Brötchen 1,20\nSumme 1,20 EUR\nMwSt 7% 0,08",
    "QUOTATION Q-2026-11\nPrepared for Mills Ltd\nTotal 1,200.00 GBP excl. VAT",
    "Faktura pro forma nr PF/3/2026\nRazem 1 230,00 zł, w tym VAT 23% 230,00 zł",
    "Facture n° F-2026-17\nTotal TTC 1 200,00 €\nTVA 20 % 200,00 €",
    "Lieferschein 4411\nRechnung folgt separat\n3 Kartons",
    "Mills Ltd\nInvoice\nNo. 7\nTotal 100.00",
    "Harvest report\nTotal 20%",
]
for loc in LOCALES.values():  # each language's titles, its pro formas and its not-invoices
    vat = loc["review"]["vat_words"][0]
    not_invoices += [f"{title}\n{vat} 20%" for title in loc["words"]["title"][:2]]
    others = loc["review"]["not_invoice_words"][:4]
    not_invoices += [f"{w.capitalize()} 7\n{vat} 20%" for w in others]
    not_invoices += [f"{w.upper()}\n{vat} 20%" for w in loc["review"]["never_invoice"][:2]]
# check marks, only where check digits proved the value. Proven: a number with its prefix, Italy's
# without it, an IBAN with or without its country code. Shown by `review` but not proven: ten
# digits no country's check digits hold for (the Czech shape has none), a Czech number of nine
# digits and a Bulgarian one of ten, a Spanish, a Slovenian and a Latvian number (shape alone).
# Proven again: a Czech number of eight digits, a Bulgarian one of nine. Not proven: a changed
# digit, no country's shape. And sums that add up, do not, or are not all there
by_country = {c: vats[5 * i] for i, c in enumerate(COUNTRIES)}
marked = [
    {"SELLER_VAT": vats[0], "BUYER_VAT": "00743110157", "IBAN": pl_iban, "NET": "100,00",
     "VAT": "23,00", "TOTAL": "123,00"},
    {"SELLER_VAT": vats[30][2:], "BUYER_VAT": "CHE-123.456.789", "IBAN": pl_iban[2:],
     "NET": "100,00", "VAT": "23,00", "TOTAL": "124,00"},
    {"SELLER_VAT": "1234567891", "BUYER_VAT": "CZ123456789", "IBAN": "GB00", "NET": "10",
     "TOTAL": "13"},
    {"SELLER_VAT": by_country["ES"], "BUYER_VAT": by_country["SI"]},
    {"SELLER_VAT": by_country["LV"], "BUYER_VAT": "BG1234567890"},
    {"SELLER_VAT": by_country["CZ"], "BUYER_VAT": by_country["GR"]},
    {"SELLER_VAT": by_country["BG"], "BUYER_VAT": "DE 123"},
    {"SELLER_VAT": vats[125], "BUYER_VAT": by_country["PL"][2:]},
]  # fmt: skip
cases = {
    "review": review_cases,
    "checks": [{"values": v, "want": checks(v)} for v in marked],
    "is_invoice": {t: list(is_invoice(t)) for t in not_invoices},
    "vat": {v: vat_valid(v) for v in vats},
    "vat_check": {v: vat_check(v) for v in vats},
    "iban": {i: iban_valid(i) for i in ibans},
    "compact": {v: compact(v) for v in vats[:5] + ibans[:3]},
    "cents": {a: (None if (x := amount(a)) is None else int(x * 100)) for a in amounts},
    # the identifiers the rules find: matches that take in a group, and the checked test invoices
    "identifiers": {
        t: identifiers(t)
        for t in swallowed + [r["text"] for r in read_split("text", Path("data/test"))]
    },
    "first_values": [
        {"text": t, "spans": sp, "want": first_values(t, [Span(*x) for x in sp])}
        for t, sp in pieces
    ],
}
path = Path(__file__).with_name("fields_cases.json")
path.write_text(
    json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
)
