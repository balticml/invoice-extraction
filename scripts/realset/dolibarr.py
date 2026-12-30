"""Invoices from Dolibarr in its own PDF layouts, for the real-layout test set.

    docker compose -p doli -f realset-tools/dolibarr.yml --env-file realset-tools/.env up -d
    uv run python scripts/realset/dolibarr.py --per-language 7 --out data/real/dolibarr

A local Dolibarr (realset-tools/, not committed) gets, per language, a made-up seller (name,
address, VAT number, bank account) and made-up customers; invoices with a few lines are created,
validated and printed with Dolibarr's own templates ("sponge" and "crabe") in French, Spanish or
German. Each PDF is written with a JSON of the values the invoice carries, read back from
Dolibarr after validation (number, dates, totals), for scripts/realset/label.py. No real company
or person; the containers and their volumes are removed after the export.
"""

from __future__ import annotations

import argparse
import base64
import json
import random
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
from faker import Faker

from invoice_extraction.fields import make_iban, make_vat

BASE = "http://127.0.0.1:8090/api/index.php"
TOOLS = Path("realset-tools")
LANGS = {  # language: (Dolibarr locale, country code, Dolibarr country id, Faker locale, VAT rate)
    "fr": ("fr_FR", "FR", 1, "fr_FR", 20),
    "es": ("es_ES", "ES", 4, "es_ES", 21),
    "de": ("de_DE", "DE", 5, "de_DE", 19),
    "en": ("en_GB", "GB", 7, "en_GB", 20),
    "pl": ("pl_PL", "PL", 184, "pl_PL", 23),
    "lt": ("lt_LT", "LT", 139, "lt_LT", 21),
}
TEMPLATES = ("sponge", "crabe")
ITEMS = {
    "fr": ["Maintenance informatique", "Licence logicielle annuelle", "Conseil (jour)", "Câblage réseau",
           "Formation utilisateurs", "Hébergement web (mois)", "Écran 27 pouces"],
    "es": ["Mantenimiento informático", "Licencia de software anual", "Consultoría (día)",
           "Cableado de red", "Formación de usuarios", "Alojamiento web (mes)", "Monitor 27 pulgadas"],
    "de": ["IT-Wartung", "Softwarelizenz (Jahr)", "Beratung (Tag)", "Netzwerkverkabelung",
           "Anwenderschulung", "Webhosting (Monat)", "Monitor 27 Zoll"],
    "en": ["IT maintenance", "Annual software licence", "Consulting (day)", "Network cabling",
           "User training", "Web hosting (month)", "27-inch monitor"],
    "pl": ["Serwis informatyczny", "Licencja na oprogramowanie (rok)", "Doradztwo (dzień)",
           "Okablowanie sieciowe", "Szkolenie użytkowników", "Hosting (miesiąc)", "Monitor 27 cali"],
    "lt": ["IT priežiūra", "Programinės įrangos licencija (metai)", "Konsultacija (diena)",
           "Tinklo kabeliai", "Naudotojų mokymai", "Svetainės talpinimas (mėn.)", "Monitorius 27 col."],
}  # fmt: skip


def stamp(day: date) -> int:
    """Noon UTC of the day as a Unix time, so no time zone moves it to the day before."""
    return int(datetime(day.year, day.month, day.day, 12, tzinfo=UTC).timestamp())


def day_of(unix: object) -> str:
    return datetime.fromtimestamp(int(str(unix)), tz=UTC).date().isoformat()


def env() -> dict[str, str]:
    return dict(line.split("=", 1) for line in (TOOLS / ".env").read_text().split())


def sql(statement: str) -> None:
    pw = env()["DB_PW"]
    subprocess.run(
        [
            "docker",
            "exec",
            "doli-db-1",
            "mariadb",
            "-uroot",
            f"-p{pw}",
            "dolibarr",
            "-e",
            statement,
        ],
        check=True,
        capture_output=True,
    )


def set_const(name: str, value: str) -> None:
    v = value.replace("'", "''")
    sql(
        f"DELETE FROM llx_const WHERE name='{name}' AND entity IN (0,1);"
        f"INSERT INTO llx_const (name, entity, value, type, visible) VALUES ('{name}', 1, '{v}', 'chaine', 0);"
    )


class Api:
    def __init__(self) -> None:
        login = httpx.post(f"{BASE}/login", json={"login": "admin", "password": env()["DOLI_PW"]})
        login.raise_for_status()
        self.headers = {"DOLAPIKEY": login.json()["success"]["token"], "Accept": "application/json"}

    def call(self, method: str, path: str, body: object = None) -> object:
        r = httpx.request(method, f"{BASE}{path}", headers=self.headers, json=body, timeout=120)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json()


def seller(api: Api, lang: str, fake: Faker, rng: random.Random) -> dict[str, str]:
    """A made-up company as the instance's own, with a bank account; returns its printed values."""
    locale, country, country_id, _, _ = LANGS[lang]
    name = str(fake.company())
    vat = make_vat(country, rng)
    iban = make_iban(country, rng)
    for k, v in {
        "MAIN_INFO_SOCIETE_NOM": name,
        "MAIN_INFO_SOCIETE_ADDRESS": str(fake.street_address()),
        "MAIN_INFO_SOCIETE_ZIP": str(fake.postcode()),
        "MAIN_INFO_SOCIETE_TOWN": str(fake.city()),
        "MAIN_INFO_SOCIETE_COUNTRY": f"{country_id}:{country}:{country}",
        "MAIN_INFO_TVAINTRA": vat,
        "MAIN_LANG_DEFAULT": locale,
    }.items():
        set_const(k, v)
    account = api.call(
        "POST",
        "/bankaccounts",
        {
            "ref": (ref := f"B{rng.randrange(10**6)}"), "label": f"Compte {ref}", "type": 1,
            "courant": 1, "currency_code": "EUR", "country_id": country_id,
            "bank": str(fake.company()), "iban": iban, "iban_prefix": iban,
            "bic": "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(6)) + "2X",
            "date_solde": stamp(date(2026, 1, 1)),
        },
    )  # fmt: skip
    set_const("FACTURE_RIB_NUMBER", str(account))
    return {"SELLER": name, "SELLER_VAT": vat, "IBAN": iban, "account": str(account)}


def invoice(
    api: Api, lang: str, fake: Faker, rng: random.Random, sold: dict[str, str]
) -> dict[str, object]:
    locale, country, country_id, _, rate = LANGS[lang]
    buyer_vat = make_vat(country, rng)
    customer = api.call(
        "POST",
        "/thirdparties",
        {
            "name": str(fake.company()), "client": 1, "code_client": "auto",
            "address": str(fake.street_address()), "zip": str(fake.postcode()),
            "town": str(fake.city()), "country_id": country_id, "tva_intra": buyer_vat,
            "default_lang": locale,
        },
    )  # fmt: skip
    issued = date(2026, 1, 5) + timedelta(days=rng.randrange(300))
    lines = [
        {
            "desc": rng.choice(ITEMS[lang]), "qty": rng.choice([1, 1, 2, 3, 5, 10]),
            "subprice": round(rng.uniform(15, 1800), 2), "tva_tx": rate, "product_type": 1,
        }
        for _ in range(rng.randint(1, 5))
    ]  # fmt: skip
    created = api.call(
        "POST",
        "/invoices",
        {
            "socid": customer, "type": 0, "date": stamp(issued),
            "cond_reglement_id": rng.choice([2, 2, 4]), "mode_reglement_id": 2,
            "fk_account": int(sold["account"]), "lines": lines,
        },
    )  # fmt: skip
    api.call("POST", f"/invoices/{created}/validate", {"notrigger": 0})
    inv = api.call("GET", f"/invoices/{created}")
    assert isinstance(inv, dict)
    customer_row = api.call("GET", f"/thirdparties/{customer}")
    assert isinstance(customer_row, dict)
    return {
        "id": created,
        "ref": inv["ref"],
        "values": {
            "SELLER": sold["SELLER"], "SELLER_VAT": sold["SELLER_VAT"],
            "BUYER": customer_row["name"], "BUYER_VAT": buyer_vat, "NUMBER": inv["ref"],
            "ISSUE_DATE": day_of(inv["date"]),
            "DUE_DATE": day_of(inv["date_lim_reglement"]),
            "NET": inv["total_ht"], "VAT": inv["total_tva"], "TOTAL": inv["total_ttc"],
            "IBAN": sold["IBAN"],
        },
    }  # fmt: skip


def pdf(api: Api, ref: str, template: str, locale: str) -> bytes:
    out = api.call(
        "PUT",
        "/documents/builddoc",
        {"modulepart": "invoice", "original_file": f"{ref}/{ref}.pdf", "doctemplate": template, "langcode": locale},
    )  # fmt: skip
    assert isinstance(out, dict)
    return base64.b64decode(out["content"])


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--per-language", type=int, default=7)
    p.add_argument("--out", type=Path, default=Path("data/real/dolibarr"))
    p.add_argument("--seed", type=int, default=11)
    p.add_argument(
        "--langs", default="fr,es,de", help="the test set: fr,es,de; training adds en,pl,lt"
    )
    p.add_argument("--new-seller-every", type=int, default=3)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    sql("INSERT IGNORE INTO llx_document_model (nom, type, entity) VALUES ('crabe', 'invoice', 1);")
    api = Api()
    rng = random.Random(a.seed)
    for lang in a.langs.split(","):
        locale = LANGS[lang][0]
        fake = Faker(LANGS[lang][3])
        fake.seed_instance(rng.getrandbits(32))
        for k in range(a.per_language):
            if k % a.new_seller_every == 0:  # a new seller every few invoices
                sold = seller(api, lang, fake, rng)
            row = invoice(api, lang, fake, rng, sold)
            template = TEMPLATES[k % 2]
            name = f"dolibarr-{lang}-{k:02d}"
            (a.out / f"{name}.pdf").write_bytes(pdf(api, str(row["ref"]), template, locale))
            meta = {
                "id": name,
                "lang": lang,
                "tool": "Dolibarr 20",
                "layout": template,
                "values": row["values"],
            }
            (a.out / f"{name}.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=1), "utf-8", newline="\n"
            )
            print(name, template)


if __name__ == "__main__":
    main()
