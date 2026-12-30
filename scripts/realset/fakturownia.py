"""Invoices from Fakturownia in its own PDF layouts, for the real-layout test set.

    FAKTUROWNIA_DOMAIN=<account> FAKTUROWNIA_API_TOKEN=<token> uv run python scripts/realset/fakturownia.py --check
    FAKTUROWNIA_DOMAIN=<account> FAKTUROWNIA_API_TOKEN=<token> uv run python scripts/realset/fakturownia.py --count 20

A trial account (the token comes from the environment and is never written to a file) issues
VAT invoices to made-up companies, each printed in Fakturownia's own PDF layout and language; the values come back from the API after the invoice is saved. Writes a PDF and a JSON
of its values per invoice to data/real/fakturownia/, for scripts/realset/label.py. `--check`
only reads the account and creates nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
from faker import Faker

from invoice_extraction.fields import make_vat

ITEMS = {
    "pl": ["Serwis informatyczny", "Licencja na oprogramowanie (rok)", "Doradztwo (dzień)",
           "Okablowanie sieciowe", "Szkolenie użytkowników", "Hosting (miesiąc)"],
    "en": ["IT maintenance", "Annual software licence", "Consulting (day)", "Network cabling",
           "User training", "Web hosting (month)"],
    "de": ["IT-Wartung", "Softwarelizenz (Jahr)", "Beratung (Tag)", "Netzwerkverkabelung",
           "Anwenderschulung", "Webhosting (Monat)"],
}  # fmt: skip
FAKER = {"pl": "pl_PL", "en": "en_GB", "de": "de_DE"}
COUNTRY = {"pl": "PL", "en": "GB", "de": "DE"}


class Account:
    def __init__(self) -> None:
        domain, token = (
            os.environ.get("FAKTUROWNIA_DOMAIN"),
            os.environ.get("FAKTUROWNIA_API_TOKEN"),
        )
        if not domain or not token:
            sys.exit(
                "set FAKTUROWNIA_DOMAIN (the part before .fakturownia.pl) and FAKTUROWNIA_API_TOKEN"
            )
        self.base = f"https://{domain}.fakturownia.pl"
        self.token = token
        self.http = httpx.Client(timeout=60)

    def get(self, path: str, **params: Any) -> httpx.Response:
        r = self.http.get(f"{self.base}{path}", params={"api_token": self.token, **params})
        r.raise_for_status()
        return r

    def post(self, path: str, body: dict[str, Any]) -> Any:
        r = self.http.post(f"{self.base}{path}", json={"api_token": self.token, **body})
        if r.status_code >= 400:  # Fakturownia says why in the body; the token is not in it
            sys.exit(f"{path}: {r.status_code} {r.text[:500]}")
        return r.json()


def check(account: Account) -> None:
    """Reads the account only: does the token work, and what is there already."""
    invoices = account.get("/invoices.json", page=1, per_page=5).json()
    departments = account.get("/departments.json").json()
    print(
        f"token works: {len(invoices)} invoice(s) on the first page, {len(departments)} department(s) (seller profiles)"
    )
    for d in departments:
        print(
            f"  department {d.get('id')}: name set: {bool(d.get('name'))}, tax no set: {bool(d.get('tax_no'))}"
        )


def sellers(account: Account, rng: random.Random) -> list[dict[str, Any]]:
    """The account's seller profiles (departments), each given a Polish address where allowed.

    New profiles cannot be made when the account protects its bank accounts, so invoices use
    these; the address is changed only if the account lets the API do it.
    """
    found = account.get("/departments.json").json()
    for d in found:
        pl = Faker("pl_PL")
        pl.seed_instance(rng.getrandbits(32))
        address = {
            "street": str(pl.street_address()),
            "post_code": str(pl.postcode()),
            "city": str(pl.city()),
        }
        r = account.http.put(f"{account.base}/departments/{d['id']}.json",
                             json={"api_token": account.token, "department": address})  # fmt: skip
        print(f"seller profile {d['id']}: address {'updated' if r.status_code < 400 else 'kept'}")
    return list(account.get("/departments.json").json())


def invoice(
    account: Account, lang: str, fake: Faker, rng: random.Random, seller: dict[str, Any]
) -> tuple[int, dict[str, str]]:
    country = COUNTRY[lang]
    buyer_vat = make_vat(country, rng)
    issued = date(2026, 1, 5) + timedelta(days=rng.randrange(300))
    due = issued + timedelta(days=rng.choice([7, 14, 30]))
    body = {
        "invoice": {
            "kind": "vat", "lang": lang, "issue_date": issued.isoformat(), "sell_date": issued.isoformat(),
            "payment_to": due.isoformat(), "payment_type": "transfer",
            "department_id": seller["id"],
            "buyer_name": str(fake.company()), "buyer_tax_no": buyer_vat,
            "buyer_street": str(fake.street_address()), "buyer_post_code": str(fake.postcode()),
            "buyer_city": str(fake.city()),
            "positions": [
                {"name": rng.choice(ITEMS[lang]), "tax": 23, "quantity": rng.choice([1, 1, 2, 3, 5]),
                 "total_price_gross": round(rng.uniform(50, 4000), 2)}
                for _ in range(rng.randint(1, 4))
            ],
        }
    }  # fmt: skip
    made = account.post("/invoices.json", body)
    return int(made["id"]), {
        "SELLER": made["seller_name"], "SELLER_VAT": made["seller_tax_no"],
        "BUYER": made["buyer_name"], "BUYER_VAT": made["buyer_tax_no"], "NUMBER": made["number"],
        "ISSUE_DATE": made["issue_date"], "DUE_DATE": made["payment_to"],
        "NET": str(made["price_net"]), "VAT": str(made["price_tax"]), "TOTAL": str(made["price_gross"]),
        "IBAN": re.sub(r"\s", "", str(made.get("seller_bank_account") or "")),
    }  # fmt: skip


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--check", action="store_true", help="only test the token; create nothing")
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--langs", default="pl,en,de")
    p.add_argument("--out", type=Path, default=Path("data/real/fakturownia"))
    p.add_argument("--seed", type=int, default=22)
    a = p.parse_args()
    account = Account()
    if a.check:
        check(account)
        return
    a.out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(a.seed)
    profiles = sellers(account, rng)
    if not profiles:
        sys.exit("the account has no seller profile to issue invoices from")
    langs = a.langs.split(",")
    for k in range(a.count):
        lang = langs[k % len(langs)]
        fake = Faker(FAKER[lang])
        fake.seed_instance(rng.getrandbits(32))
        name = f"fakturownia-{lang}-{k:02d}"
        if (a.out / f"{name}.json").exists():  # done in an earlier run
            continue
        number, values = invoice(account, lang, fake, rng, profiles[k % len(profiles)])
        (a.out / f"{name}.pdf").write_bytes(account.get(f"/invoices/{number}.pdf").content)
        meta = {
            "id": name,
            "lang": lang,
            "tool": "Fakturownia",
            "layout": "default",
            "values": values,
        }
        (a.out / f"{name}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), "utf-8", newline="\n"
        )
        print(name)


if __name__ == "__main__":
    main()
