"""Invoices from InvoiceShelf in its own PDF templates: a tool the model never trains on.

    uv run python scripts/realset/invoiceshelf.py --count 72

A local InvoiceShelf 2.4.7 (realset-tools/invoiceshelf, Docker; the test login is in its .env)
issues VAT invoices from made-up sellers to made-up buyers, each in one of its three templates
and in one of 24 languages, with the language's usual date format; the seller's IBAN goes in the
invoice notes, as its users print it. The values come back from the API after the invoice is
saved. Writes a PDF and a JSON of its values per invoice to data/real/invoiceshelf/, for
scripts/realset/label.py. Nothing here is used for training. The set was the fresh test of
v1.2.0; the rules of review.py written after it were tuned on it.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import httpx
from faker import Faker

from invoice_extraction.fields import make_iban, make_vat
from invoice_extraction.invoice import COUNTRY, CURRENCY, FAKER_LOCALE, ITEMS, VAT_RATES
from invoice_extraction.locales import LOCALES

BASE = "http://localhost:8090"
ENV = Path("realset-tools/invoiceshelf/.env")
COMPANIES = Path("realset-tools/invoiceshelf/companies.json")  # language: company id
OUT = Path("data/real/invoiceshelf")
LANGS = ("en", "pl", "de", "fr", "es", "lt", "bg", "cs", "da", "el", "et", "fi", "hr", "hu",
         "it", "lv", "nl", "no", "pt", "ro", "sk", "sl", "sv", "uk")  # fmt: skip
TEMPLATES = ("invoice1", "invoice2", "invoice3")
DATE_FORMAT = {  # carbon (PHP) and moment formats of each language's usual numeric date
    "en": ("d/m/Y", "DD/MM/YYYY"), "sv": ("Y-m-d", "YYYY-MM-DD"), "lt": ("Y-m-d", "YYYY-MM-DD"),
    "hu": ("Y.m.d", "YYYY.MM.DD"), "nl": ("d-m-Y", "DD-MM-YYYY"), "fr": ("d/m/Y", "DD/MM/YYYY"),
    "es": ("d/m/Y", "DD/MM/YYYY"), "it": ("d/m/Y", "DD/MM/YYYY"), "pt": ("d/m/Y", "DD/MM/YYYY"),
    "el": ("d/m/Y", "DD/MM/YYYY"),
}  # fmt: skip
CENT = Decimal("0.01")
RUN = int(time.time())  # customers are unique by e-mail: one run apart from another


class Shelf:
    def __init__(self) -> None:
        env = dict(line.split("=", 1) for line in ENV.read_text().splitlines() if "=" in line)
        self.http = httpx.Client(base_url=BASE, timeout=120, headers={"Accept": "application/json"})
        r = self.http.post(
            "/api/v1/auth/login",
            json={
                "username": env["IS_EMAIL"],
                "password": env["IS_PASSWORD"],
                "device_name": "realset",
            },
        )
        r.raise_for_status()
        self.http.headers["Authorization"] = f"Bearer {r.json()['token']}"
        self.company = self.get("/api/v1/current-company")["data"]
        self.http.headers["company"] = str(self.company["id"])
        self.countries = {c["code"]: c["id"] for c in self.get("/api/v1/countries")["data"]}
        self.currencies = {c["code"]: c["id"] for c in self.get("/api/v1/currencies")["data"]}

    def get(self, path: str, **params: Any) -> Any:
        r = self.http.get(path, params=params)
        r.raise_for_status()
        return r.json()

    def send(self, method: str, path: str, body: dict[str, Any]) -> Any:
        r = self.http.request(method, path, json=body)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path}: {r.status_code} {r.text[:800]}")
        return r.json()

    def company_for(self, lang: str) -> None:
        """Work in the language's own company: a company keeps its first currency for good."""
        known = json.loads(COMPANIES.read_text()) if COMPANIES.exists() else {}
        if lang not in known:
            currency = CURRENCY[lang][0] if CURRENCY[lang][0] in self.currencies else "EUR"
            made = self.send("POST", "/api/v1/companies", {
                "name": f"realset {lang}", "currency": self.currencies[currency],
                "address": {"country_id": self.countries[COUNTRY[lang]]},
            })["data"]  # fmt: skip
            known[lang] = made["id"]
            COMPANIES.write_text(json.dumps(known, indent=1), "utf-8", newline="\n")
        self.http.headers["company"] = str(known[lang])


def cents(x: Decimal) -> int:
    return int((x * 100).to_integral_value(ROUND_HALF_UP))


def main() -> None:  # noqa: PLR0915 (one invoice, top to bottom)
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=72)
    p.add_argument("--overwrite", action="store_true", help="export again over existing files")
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(41)
    shelf = Shelf()
    for i in range(a.count):
        lang = LANGS[i % len(LANGS)]
        template = TEMPLATES[(i // len(LANGS) + i) % len(TEMPLATES)]
        doc_id = f"invoiceshelf-{lang}-{i:02d}"
        if (OUT / f"{doc_id}.json").exists() and not a.overwrite:
            continue
        fake = Faker(FAKER_LOCALE[lang])
        fake.seed_instance(rng.getrandbits(32))
        country = COUNTRY[lang]
        seller, buyer = fake.company(), fake.company()
        seller_vat = (
            make_vat(country, rng) if country != "UA" else str(rng.randint(10**11, 10**12 - 1))
        )
        buyer_vat = (
            make_vat(country, rng) if country != "UA" else str(rng.randint(10**11, 10**12 - 1))
        )
        iban = make_iban(country, rng)
        carbon, moment = DATE_FORMAT.get(lang, ("d.m.Y", "DD.MM.YYYY"))
        shelf.company_for(lang)
        address = {"address_street_1": fake.street_address(), "city": fake.city(),
                   "zip": fake.postcode(), "country_id": shelf.countries[country]}  # fmt: skip
        while True:  # company names are unique across companies: draw again on a clash
            r = shelf.http.put(
                "/api/v1/company", json={"name": seller, "vat_id": seller_vat, "address": address}
            )
            if r.status_code != 422 or "name" not in r.json().get("errors", {}):
                r.raise_for_status()
                break
            seller = fake.company()
        # the VAT number in the seller's address block, as an EU invoice must print it (the
        # buyer's comes with {CONTACT_TAX_ID})
        vat_label = (LOCALES[lang]["words"]["vat_id"][0] if lang in LOCALES
                     else {"en": "VAT No.", "pl": "NIP", "de": "USt-IdNr.", "fr": "N° TVA",
                           "es": "NIF", "lt": "PVM kodas"}[lang])  # fmt: skip
        shelf.send("POST", "/api/v1/company/settings", {"settings": {
            "language": lang, "carbon_date_format": carbon, "moment_date_format": moment,
            "time_zone": "Europe/Warsaw", "fiscal_year": "1-12",
            "invoice_company_address_format": "<h3><strong>{COMPANY_NAME}</strong></h3>"
            "<p>{COMPANY_ADDRESS_STREET_1}</p><p>{COMPANY_ZIP_CODE} {COMPANY_CITY}</p>"
            f"<p>{{COMPANY_COUNTRY}}</p><p>{vat_label}: {{COMPANY_VAT}}</p>",
            "invoice_billing_address_format": "<h3>{BILLING_ADDRESS_NAME}</h3>"
            "<p>{BILLING_ADDRESS_STREET_1}</p><p>{BILLING_ZIP_CODE} {BILLING_CITY}</p>"
            "<p>{BILLING_COUNTRY}</p><p>{CONTACT_TAX_ID}</p>",
        }})  # fmt: skip
        currency_id = int(
            shelf.get("/api/v1/company/settings", **{"settings[]": ["currency"]})["currency"]
        )
        customer = shelf.send("POST", "/api/v1/customers", {
            "name": buyer, "email": f"buyer{i}.{RUN}@buyer.example", "currency_id": currency_id,
            "tax_id": buyer_vat if rng.random() < 0.7 else None,
            "billing": {"name": buyer, "address_street_1": fake.street_address(), "city": fake.city(),
                        "zip": fake.postcode(), "country_id": shelf.countries[country]},
        })["data"]  # fmt: skip
        rate = Decimal(str(VAT_RATES[lang][0]))
        tax_name = LOCALES[lang]["review"]["vat_words"][0] if lang in LOCALES else "VAT"
        tax_name = f"{tax_name} {rate:g}%"  # tax names are unique in a company
        known = {t["name"]: t for t in shelf.get("/api/v1/tax-types", limit="all")["data"]}
        tax_type = known.get(tax_name) or shelf.send("POST", "/api/v1/tax-types", {
            "name": tax_name, "calculation_type": "percentage", "percent": float(rate),
            "compound_tax": False, "collective_tax": 0,
        })["data"]  # fmt: skip
        items, net = [], Decimal(0)
        for _ in range(rng.choice((1, 2, 3))):
            qty = rng.choice((1, 2, 3, 5, 10))
            price = Decimal(rng.uniform(20, 900)).quantize(CENT)
            line = (price * qty).quantize(CENT)
            net += line
            items.append({"name": rng.choice(ITEMS[lang]), "description": "", "quantity": qty,
                          "price": cents(price), "discount_type": "fixed", "discount": 0,
                          "discount_val": 0, "tax": 0, "total": cents(line), "taxes": []})  # fmt: skip
        vat = (net * rate / 100).quantize(CENT, ROUND_HALF_UP)
        issued = date(2026, 1, 1) + timedelta(days=rng.randrange(300))
        spaced = " ".join(iban[k : k + 4] for k in range(0, len(iban), 4))
        invoice = shelf.send("POST", "/api/v1/invoices", {
            "invoice_date": issued.isoformat(),
            "due_date": (issued + timedelta(days=rng.choice((14, 30)))).isoformat(),
            "customer_id": customer["id"], "invoice_number": f"INV-{RUN % 10000:04d}-{i + 1:03d}", "exchange_rate": 1,
            "discount_type": "fixed", "discount": 0, "discount_val": 0,
            "sub_total": cents(net), "tax": cents(vat), "total": cents(net + vat),
            "template_name": template, "items": items, "notes": f"IBAN: {spaced}",
            "taxes": [{"tax_type_id": tax_type["id"], "name": tax_type["name"], "percent": float(rate),
                       "amount": cents(vat), "compound_tax": 0}],
        })["data"]  # fmt: skip
        pdf = shelf.http.get(f"/invoices/pdf/{invoice['unique_hash']}")
        start = pdf.content.find(b"%PDF")  # the PDF can come after a stray newline
        if pdf.status_code >= 400 or start < 0:
            raise SystemExit(f"pdf {doc_id}: {pdf.status_code} {pdf.text[:300]}")
        (OUT / f"{doc_id}.pdf").write_bytes(pdf.content[start:])
        values = {
            "SELLER": seller, "SELLER_VAT": seller_vat, "BUYER": buyer,
            "NUMBER": invoice["invoice_number"], "ISSUE_DATE": issued.isoformat(),
            "DUE_DATE": invoice["due_date"][:10], "NET": f"{net:.2f}", "VAT": f"{vat:.2f}",
            "TOTAL": f"{net + vat:.2f}", "IBAN": iban,
        }  # fmt: skip
        if customer.get("tax_id"):
            values["BUYER_VAT"] = customer["tax_id"]
        meta = {
            "id": doc_id,
            "lang": lang,
            "tool": "InvoiceShelf",
            "layout": template,
            "values": values,
        }
        (OUT / f"{doc_id}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), "utf-8", newline="\n"
        )
        print(doc_id, template)


if __name__ == "__main__":
    main()
