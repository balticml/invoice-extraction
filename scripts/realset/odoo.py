"""Invoices from Odoo 17 in its own PDF layouts, for the real-layout test set.

    docker compose -p odoo -f realset-tools/odoo.yml --env-file realset-tools/.env up -d
    uv run python scripts/realset/odoo.py --per-language 6 --out data/real/odoo

A local Odoo (realset-tools/, not committed; a fresh database with Odoo's default local admin)
gets one made-up company per language with its national chart of accounts (l10n_fr, l10n_es,
l10n_de) and a bank account; invoices to made-up customers are posted and printed with Odoo's
invoice report in the customer's language, the company's document layout switched between
Odoo's four (standard, boxed, bold, striped). Each PDF is written with a JSON of the values the
posted invoice carries, for scripts/realset/label.py. The containers and volumes are removed
after the export.
"""

from __future__ import annotations

import argparse
import json
import random
import xmlrpc.client
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
from faker import Faker

from invoice_extraction.fields import make_iban, make_vat

URL = "http://127.0.0.1:8069"
DB, USER, PASSWORD = "realset", "admin", "admin"  # a fresh local database's default admin
LANGS = {  # language: (Odoo locale, country code, chart template, Faker locale)
    "fr": ("fr_FR", "FR", "fr", "fr_FR"),
    "es": ("es_ES", "ES", "es_pymes", "es_ES"),
    "de": ("de_DE", "DE", "de_skr03", "de_DE"),
}
LAYOUTS = ("standard", "boxed", "bold", "striped")
ITEMS = {
    "fr": ["Maintenance informatique", "Licence logicielle annuelle", "Conseil (jour)",
           "Câblage réseau", "Formation utilisateurs", "Hébergement web (mois)"],
    "es": ["Mantenimiento informático", "Licencia de software anual", "Consultoría (día)",
           "Cableado de red", "Formación de usuarios", "Alojamiento web (mes)"],
    "de": ["IT-Wartung", "Softwarelizenz (Jahr)", "Beratung (Tag)", "Netzwerkverkabelung",
           "Anwenderschulung", "Webhosting (Monat)"],
}  # fmt: skip


class Odoo:
    def __init__(self) -> None:
        self.uid = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/common").authenticate(
            DB, USER, PASSWORD, {}
        )
        self.models = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/object", allow_none=True)
        self.http = httpx.Client(base_url=URL, timeout=300)
        r = self.http.post(
            "/web/session/authenticate",
            json={"jsonrpc": "2.0", "params": {"db": DB, "login": USER, "password": PASSWORD}},
        )
        r.raise_for_status()

    def __call__(self, model: str, method: str, *args: Any, **kw: Any) -> Any:
        # our made-up VAT numbers pass our own checks, not always python-stdnum's (a French SIREN
        # is not Luhn-checked here), so Odoo's VAT validation is off for this set
        kw["context"] = {"no_vat_validation": True, **kw.get("context", {})}
        try:
            return self.models.execute_kw(DB, self.uid, PASSWORD, model, method, list(args), kw)
        except xmlrpc.client.Fault as err:  # done, but Odoo cannot send back a None
            if "cannot marshal None" in err.faultString:
                return None
            raise

    def ref(self, xmlid: str) -> int:
        module, name = xmlid.split(".")
        rows = self(
            "ir.model.data",
            "search_read",
            [["module", "=", module], ["name", "=", name]],
            fields=["res_id"],
        )
        return int(rows[0]["res_id"])

    def pdf(self, move: int) -> bytes:
        r = self.http.get(f"/report/pdf/account.report_invoice/{move}")
        r.raise_for_status()
        return r.content


def company(odoo: Odoo, lang: str, fake: Faker, rng: random.Random) -> dict[str, Any]:
    _, country, chart, _ = LANGS[lang]
    country_id = odoo("res.country", "search", [["code", "=", country]])[0]
    vat = make_vat(country, rng)
    cid = odoo(
        "res.company", "create",
        {"name": str(fake.company()), "street": str(fake.street_address()), "zip": str(fake.postcode()),
         "city": str(fake.city()), "country_id": country_id, "vat": vat, "currency_id": odoo.ref("base.EUR")},
    )  # fmt: skip
    odoo("res.users", "write", [odoo.uid], {"company_ids": [(4, cid)], "company_id": cid})
    odoo("account.chart.template", "try_loading", [], chart, cid)
    partner = odoo("res.company", "read", [cid], fields=["partner_id", "name"])[0]
    iban = make_iban(country, rng)
    bank = odoo(
        "res.partner.bank", "create",
        {"acc_number": iban, "partner_id": partner["partner_id"][0], "company_id": cid, "allow_out_payment": True},
    )  # fmt: skip
    return {
        "id": cid,
        "name": partner["name"],
        "vat": vat,
        "iban": iban,
        "bank": bank,
        "country_id": country_id,
    }


def invoice(
    odoo: Odoo, lang: str, fake: Faker, rng: random.Random, co: dict[str, Any]
) -> tuple[int, dict[str, str]]:
    locale, country = LANGS[lang][0], LANGS[lang][1]
    buyer_vat = make_vat(country, rng)
    customer = odoo(
        "res.partner", "create",
        {"name": str(fake.company()), "is_company": True, "street": str(fake.street_address()),
         "zip": str(fake.postcode()), "city": str(fake.city()), "country_id": co["country_id"],
         "vat": buyer_vat, "lang": locale, "company_id": co["id"]},
    )  # fmt: skip
    tax = odoo("res.company", "read", [co["id"]], fields=["account_sale_tax_id"])[0][
        "account_sale_tax_id"
    ]
    term = odoo.ref(
        rng.choice(["account.account_payment_term_30days", "account.account_payment_term_15days"])
    )
    issued = date(2026, 1, 5) + timedelta(days=rng.randrange(300))
    lines = [
        (0, 0, {"name": rng.choice(ITEMS[lang]), "quantity": rng.choice([1, 1, 2, 3, 5, 10]),
                "price_unit": round(rng.uniform(15, 1800), 2), "tax_ids": [(6, 0, [tax[0]])] if tax else []})
        for _ in range(rng.randint(1, 5))
    ]  # fmt: skip
    move = odoo(
        "account.move", "create",
        {"move_type": "out_invoice", "partner_id": customer, "invoice_date": issued.isoformat(),
         "invoice_payment_term_id": term, "partner_bank_id": co["bank"], "company_id": co["id"],
         "invoice_line_ids": lines},
        context={"allowed_company_ids": [co["id"]]},
    )  # fmt: skip
    odoo("account.move", "action_post", [move], context={"allowed_company_ids": [co["id"]]})
    m = odoo(
        "account.move", "read", [move],
        fields=["name", "invoice_date", "invoice_date_due", "amount_untaxed", "amount_tax", "amount_total", "partner_id"],
    )[0]  # fmt: skip
    return move, {
        "SELLER": co["name"], "SELLER_VAT": co["vat"], "BUYER": m["partner_id"][1],
        "BUYER_VAT": buyer_vat, "NUMBER": m["name"], "ISSUE_DATE": m["invoice_date"],
        "DUE_DATE": m["invoice_date_due"], "NET": str(m["amount_untaxed"]),
        "VAT": str(m["amount_tax"]), "TOTAL": str(m["amount_total"]), "IBAN": co["iban"],
    }  # fmt: skip


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--per-language", type=int, default=6)
    p.add_argument("--out", type=Path, default=Path("data/real/odoo"))
    p.add_argument("--seed", type=int, default=12)
    p.add_argument("--new-company-every", type=int, default=0, help="0: one company per language")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    odoo = Odoo()
    codes = [v[0] for v in LANGS.values()]
    langs = odoo("res.lang", "search", [["code", "in", codes], ["active", "in", [True, False]]])
    wizard = odoo("base.language.install", "create", {"lang_ids": [(6, 0, langs)]})
    odoo("base.language.install", "lang_install", [wizard])
    odoo("ir.config_parameter", "set_param", "report.url", "http://127.0.0.1:8069")
    rng = random.Random(a.seed)
    for lang in LANGS:
        fake = Faker(LANGS[lang][3])
        fake.seed_instance(rng.getrandbits(32))
        co = company(odoo, lang, fake, rng)
        for k in range(a.per_language):
            if k and a.new_company_every and k % a.new_company_every == 0:
                co = company(odoo, lang, fake, rng)
            layout = LAYOUTS[k % len(LAYOUTS)]
            odoo(
                "res.company",
                "write",
                [co["id"]],
                {"external_report_layout_id": odoo.ref(f"web.external_layout_{layout}")},
            )
            move, values = invoice(odoo, lang, fake, rng, co)
            name = f"odoo-{lang}-{k:02d}"
            (a.out / f"{name}.pdf").write_bytes(odoo.pdf(move))
            meta = {"id": name, "lang": lang, "tool": "Odoo 17", "layout": layout, "values": values}
            (a.out / f"{name}.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=1), "utf-8", newline="\n"
            )
            print(name, layout)


if __name__ == "__main__":
    main()
