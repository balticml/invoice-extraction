"""Invoices from Invoice Ninja in its own PDF designs: layouts the model never trains on.

    uv run python scripts/realset/ninja.py --count 40

A local Invoice Ninja (realset-tools/ninja, Docker; the login is the test account in its .env)
issues VAT invoices from made-up sellers to made-up buyers, each in one of Invoice Ninja's
designs and in the buyer's language; the values come back from the API after the invoice is
saved. Writes a PDF and a JSON of its values per invoice to data/real/ninja/, for
scripts/realset/label.py. Nothing here is used for training.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
from faker import Faker

from invoice_extraction.fields import make_iban, make_vat
from invoice_extraction.locales import LOCALES

BASE = "http://localhost:8012"
ENV = Path("realset-tools/ninja/.env")
OUT = Path("data/real/ninja")
LOGO = Path("realset-tools/ninja/logo.png")  # a circle and a bar, no text
LANGS = {  # language: Faker locale, country, currency, VAT rates, Invoice Ninja's locale code
    "en": ("en_GB", "GB", "GBP", (20, 5), "en_GB"),
    "de": ("de_DE", "DE", "EUR", (19, 7), "de"),
    "fr": ("fr_FR", "FR", "EUR", (20, 10), "fr"),
    "es": ("es_ES", "ES", "EUR", (21, 10), "es_ES"),
    "pl": ("pl_PL", "PL", "PLN", (23, 8), "pl"),
    "lt": ("lt_LT", "LT", "EUR", (21, 9), "lt"),
}
# each country's usual numeric date, as its users set it (the default prints "08/Oct/2026")
DATE_FORMAT = {
    "en": "d/m/Y",
    "de": "d.m.Y",
    "fr": "d/m/Y",
    "es": "d/m/Y",
    "pl": "d.m.Y",
    "lt": "Y-m-d",
}
ITEMS = ("Consulting", "Software licence", "Maintenance", "Training", "Hosting", "Delivery",
         "Office chairs", "Printing")  # fmt: skip
# the other languages of locale_data/ that Invoice Ninja prints (not Ukrainian), each with its own
# line items and tax name
NINJA_LOCALE = {"it": "it", "nl": "nl", "pt": "pt_PT", "sv": "sv", "da": "da", "no": "nb_NO",
                "cs": "cs", "sk": "sk", "hu": "hu", "ro": "ro", "hr": "hr", "sl": "sl", "fi": "fi",
                "et": "et", "lv": "lv_LV", "bg": "bg", "el": "el"}  # fmt: skip
NINJA_DATE = {
    "nl": "d-m-Y",
    "sv": "Y-m-d",
    "hu": "Y-m-d",
    "pt": "d/m/Y",
    "it": "d/m/Y",
    "el": "d/m/Y",
}
for _lang, _ninja in NINJA_LOCALE.items():
    _loc = LOCALES[_lang]
    LANGS[_lang] = (
        _loc["faker_locale"],
        _loc["country"],
        _loc["currency"][0],
        tuple(_loc["vat_rates"]),
        _ninja,
    )
    DATE_FORMAT[_lang] = NINJA_DATE.get(_lang, "d.m.Y")


class Ninja:
    def __init__(self) -> None:
        env = dict(
            line.split("=", 1)
            for line in ENV.read_text().splitlines()
            if "=" in line and not line.startswith("#")
        )
        self.http = httpx.Client(
            base_url=BASE, timeout=120, headers={"X-Requested-With": "XMLHttpRequest"}
        )
        r = self.http.post(
            "/api/v1/login", json={"email": env["IN_USER_EMAIL"], "password": env["IN_PASSWORD"]}
        )
        r.raise_for_status()
        account = r.json()["data"][0]
        self.http.headers["X-API-TOKEN"] = account["token"]["token"]
        self.company = account["company"]
        statics = self.get("/api/v1/statics")
        self.countries = {c["iso_3166_2"]: c["id"] for c in statics["countries"]}
        self.currencies = {c["code"]: c["id"] for c in statics["currencies"]}
        self.languages = {lang["locale"]: lang["id"] for lang in statics["languages"]}
        self.date_formats = {f["format"]: f["id"] for f in statics["date_formats"]}

    def get(self, path: str, **params: Any) -> Any:
        r = self.http.get(path, params=params)
        r.raise_for_status()
        return r.json()

    def send(self, method: str, path: str, body: dict[str, Any]) -> Any:
        r = self.http.request(method, path, json=body)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path}: {r.status_code} {r.text[:800]}")
        return r.json()["data"]

    def upload_logo(self) -> None:
        """A logo picture with no text, as a company has.

        Without one Invoice Ninja prints the company name wrapped in the logo's place, with the
        word "logo": an artefact, not a layout.
        """
        r = self.http.post(
            f"/api/v1/companies/{self.company['id']}",
            data={"_method": "PUT"},
            files={"company_logo": ("logo.png", LOGO.read_bytes(), "image/png")},
        )
        if r.status_code >= 400:
            raise SystemExit(f"logo: {r.status_code} {r.text[:500]}")
        self.company = self.get(f"/api/v1/companies/{self.company['id']}")["data"]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=40)
    p.add_argument("--overwrite", action="store_true", help="export again over existing files")
    p.add_argument("--languages", nargs="+", choices=list(LANGS), help="default: the first six")
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(31)
    ninja = Ninja()
    ninja.upload_logo()
    designs = [d for d in ninja.get("/api/v1/designs", per_page=100)["data"] if not d["is_custom"]]
    print("designs:", ", ".join(d["name"] for d in designs))
    langs = a.languages or list(LANGS)[:6]
    for i in range(a.count):
        lang = langs[i % len(langs)]
        design = designs[(i // len(langs) + i) % len(designs)]
        doc_id = f"ninja-{lang}-{i:02d}"
        if (OUT / f"{doc_id}.json").exists() and not a.overwrite:
            continue
        locale, country, currency, rates, in_locale = LANGS[lang]
        fake = Faker(locale)
        fake.seed_instance(rng.getrandbits(32))
        seller, buyer = fake.company(), fake.company()
        seller_vat, buyer_vat = make_vat(country, rng), make_vat(country, rng)
        iban = make_iban(country, rng)
        settings = {
            "name": seller, "vat_number": seller_vat, "address1": fake.street_address(),
            "city": fake.city(), "postal_code": fake.postcode(), "country_id": str(ninja.countries[country]),
            "currency_id": str(ninja.currencies[currency]), "language_id": str(ninja.languages.get(in_locale, 1)),
            "invoice_design_id": design["id"], "email": f"office{i}@seller.example",
            "custom_value1": f"IBAN {iban}", "date_format_id": str(ninja.date_formats[DATE_FORMAT[lang]]),
        }  # fmt: skip
        ninja.send(
            "PUT",
            f"/api/v1/companies/{ninja.company['id']}",
            {"settings": {**ninja.company["settings"], **settings}},
        )
        client = ninja.send("POST", "/api/v1/clients", {
            "name": buyer, "vat_number": buyer_vat if rng.random() < 0.7 else "",
            "address1": fake.street_address(), "city": fake.city(), "postal_code": fake.postcode(),
            "country_id": str(ninja.countries[country]),
            "settings": {"currency_id": str(ninja.currencies[currency]), "language_id": str(ninja.languages.get(in_locale, 1))},
            "contacts": [{"first_name": fake.first_name(), "last_name": fake.last_name(), "email": f"buyer{i}@buyer.example"}],
        })  # fmt: skip
        issued = date(2026, 1, 1) + timedelta(days=rng.randrange(300))
        rate = rates[0]
        lines = [
            {"product_key": rng.choice(LOCALES[lang]["items"] if lang in LOCALES else ITEMS), "notes": "", "quantity": rng.choice((1, 2, 3, 5, 10)),
             "cost": round(rng.uniform(20, 900), 2), "tax_name1": LOCALES[lang]["review"]["vat_words"][0] if lang in LOCALES else "VAT", "tax_rate1": rate}
            for _ in range(rng.choice((1, 2, 3)))
        ]  # fmt: skip
        inv = ninja.send("POST", "/api/v1/invoices?mark_sent=true", {
            "client_id": client["id"], "date": issued.isoformat(),
            "due_date": (issued + timedelta(days=rng.choice((14, 30)))).isoformat(),
            "line_items": lines, "design_id": design["id"],
            "footer": f"IBAN: {' '.join(iban[k:k + 4] for k in range(0, len(iban), 4))}",
        })  # fmt: skip
        pdf = ninja.http.get(f"/api/v1/invoices/{inv['id']}/download")
        pdf.raise_for_status()
        (OUT / f"{doc_id}.pdf").write_bytes(pdf.content)
        total = inv["amount"]
        vat = round(inv.get("total_taxes", 0), 2)
        values = {
            "SELLER": seller, "SELLER_VAT": seller_vat, "BUYER": buyer, "NUMBER": inv["number"],
            "ISSUE_DATE": inv["date"], "DUE_DATE": inv["due_date"], "NET": f"{total - vat:.2f}",
            "VAT": f"{vat:.2f}", "TOTAL": f"{total:.2f}", "IBAN": iban,
        }  # fmt: skip
        if client.get("vat_number"):
            values["BUYER_VAT"] = client["vat_number"]
        meta = {
            "id": doc_id,
            "lang": lang,
            "tool": "InvoiceNinja",
            "layout": design["name"],
            "values": values,
        }
        (OUT / f"{doc_id}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), "utf-8", newline="\n"
        )
        print(doc_id, design["name"])


if __name__ == "__main__":
    main()
