"""Invoices from InvoiceGenerator, a Python library with a layout of its own: never trained on.

    uv run --with InvoiceGenerator python scripts/realset/igen.py --count 36

The library (PyPI: InvoiceGenerator, by Adam Strauch) prints a Czech-style VAT invoice in English,
Czech and Portuguese. Made-up sellers and buyers, VAT numbers and IBANs with valid check digits;
the values written next to each PDF are the ones given to the library and the sums it computed.
Writes a PDF and a JSON of its values per invoice to data/real/igen/, for scripts/realset/label.py.
Nothing here is used for training, and the texts are not looked at before the model is scored on
them: a final test set.
"""

from __future__ import annotations

import argparse
import json
import os
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from babel.dates import format_date
from faker import Faker
from InvoiceGenerator.api import Client, Creator, Invoice, Item, Provider
from InvoiceGenerator.pdf import SimpleInvoice

from invoice_extraction.fields import make_iban, make_vat
from invoice_extraction.invoice import COUNTRY, CURRENCY, FAKER_LOCALE, ITEMS, VAT_RATES

OUT = Path("data/real/igen")
LANGS = {"en": "en", "cs": "cs", "pt": "pt_BR"}  # ours: the library's


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=36)
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(43)
    for i in range(a.count):
        lang = list(LANGS)[i % len(LANGS)]
        os.environ["INVOICE_LANG"] = LANGS[lang]
        doc_id = f"igen-{lang}-{i:02d}"
        fake = Faker(FAKER_LOCALE[lang])
        fake.seed_instance(rng.getrandbits(32))
        country = COUNTRY[lang]
        seller, buyer = fake.company(), fake.company()
        seller_vat, buyer_vat = make_vat(country, rng), make_vat(country, rng)
        with_buyer_vat = rng.random() < 0.7
        iban = make_iban(country, rng)
        client = Client(
            buyer, address=fake.street_address(), city=fake.city(), zip_code=fake.postcode(),
            vat_id=buyer_vat if with_buyer_vat else "",
        )  # fmt: skip
        provider = Provider(
            seller, address=fake.street_address(), city=fake.city(), zip_code=fake.postcode(),
            bank_account=iban, vat_id=seller_vat, email=f"office{i}@seller.example",
        )  # fmt: skip
        invoice = Invoice(client, provider, Creator(fake.name()))
        invoice.currency_locale = LANGS[lang]
        invoice.currency = CURRENCY[lang][0]
        invoice.number = f"{rng.choice(('FV', 'INV', '2026'))}-{rng.randint(100, 99999)}"
        issued = date(2026, 1, 1) + timedelta(days=rng.randrange(300))
        invoice.date, invoice.taxable_date = issued, issued
        invoice.payback = issued + timedelta(days=rng.choice((14, 30)))
        invoice.use_tax = True
        rate = Decimal(str(VAT_RATES[lang][0]))
        for _ in range(rng.choice((1, 2, 3))):
            price = Decimal(rng.uniform(20, 900)).quantize(Decimal("0.01"))
            invoice.add_item(
                Item(
                    rng.choice((1, 2, 3, 5, 10)),
                    price,
                    description=rng.choice(ITEMS[lang]),
                    tax=rate,
                )
            )
        SimpleInvoice(invoice).gen(str(OUT / f"{doc_id}.pdf"))
        net, total = Decimal(invoice.price), Decimal(invoice.price_tax)
        values = {
            "SELLER": seller, "SELLER_VAT": seller_vat, "BUYER": buyer, "NUMBER": invoice.number,
            "ISSUE_DATE": issued.isoformat(), "DUE_DATE": invoice.payback.isoformat(),
            "NET": f"{net:.2f}", "VAT": f"{total - net:.2f}", "TOTAL": f"{total:.2f}", "IBAN": iban,
        }  # fmt: skip
        if with_buyer_vat:
            values["BUYER_VAT"] = buyer_vat
        printed = {  # the library prints dates with babel, in the language's medium form
            "ISSUE_DATE": format_date(issued, locale=LANGS[lang]),
            "DUE_DATE": format_date(invoice.payback, locale=LANGS[lang]),
        }
        meta = {"id": doc_id, "lang": lang, "tool": "InvoiceGenerator", "layout": "simple",
                "values": values, "printed": printed}  # fmt: skip
        (OUT / f"{doc_id}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), "utf-8", newline="\n"
        )
        print(doc_id)


if __name__ == "__main__":
    main()
