"""The test invoices: written whole by a local LLM, not by the generator the model trains on.

    invoice-llm-invoices test --per-language 10
    invoice-llm-invoices train --per-language 50

A model trained on one generator's layouts would look better on more of the same than it is.
These invoices come from another source: a local LLM designs each one from scratch (layout,
wording, items, notes, the business it is for) and marks the field values with
`<span data-f="...">`. It is given only what it cannot make up correctly: VAT numbers and an IBAN
with valid check digits. Everything else is invented by it; nothing describes a real business.
The test marks were then checked by hand on the rendered text (data/test/CHECKED.md).

`train` asks the same LLM for training invoices, for other kinds of business (TRAIN_BUSINESSES)
and with a layout hint, so that the model sees invoices not made by the generator; their marks are only
checked by rules (required fields present, net + VAT = total, identifiers as given). Runs
against Ollama on this machine, resumes where it stopped, writes `data/<set>/html.jsonl`.
"""

from __future__ import annotations

import json
import random
import re
import zlib
from pathlib import Path

import httpx

from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.fields import LABELS, make_iban, make_vat
from invoice_extraction.invoice import COUNTRY, LANGUAGES

OLLAMA = "http://localhost:11434/api/generate"
ATTEMPTS = 3
LANGUAGE_NAMES = {"en": "English (UK)", "pl": "Polish", "de": "German", "fr": "French",
                  "es": "Spanish", "lt": "Lithuanian"}  # fmt: skip
TRAIN_BUSINESSES = (
    "a printing house invoicing a political party for posters", "a dentist's practice invoicing a company for employee check-ups",
    "a car repair shop invoicing a rental company", "a web designer invoicing a florist", "a security firm invoicing a shopping centre",
    "an architect invoicing a developer for drawings", "a catering company invoicing a conference organiser",
    "a garden centre invoicing a municipality for plants", "a recruitment agency invoicing a factory",
    "a photographer invoicing a wedding venue", "a laundry service invoicing a hotel", "a pest control company invoicing a restaurant",
    "a tax adviser invoicing a shop owner's company", "a scaffolding rental company invoicing a builder",
    "a coffee machine supplier invoicing an office, with a rental and a service fee", "a sports club invoicing a sponsor",
    "a translation agency invoicing a manufacturer for several languages", "a furniture maker invoicing an interior designer",
    "a courier company invoicing an online shop for a month of parcels", "an IT support firm invoicing a clinic for a quarter",
    "a solar installer invoicing a farm", "a music school invoicing a company for a team event",
    "a waste collection company invoicing a supermarket", "a video production studio invoicing a bank",
    "a locksmith invoicing a property manager", "an event equipment rental invoicing a festival",
    "a carpentry workshop invoicing a school", "a market research firm invoicing a brewery",
    "a cloud hosting provider invoicing a startup", "a driving school invoicing a logistics company for courses",
)  # fmt: skip
LAYOUT_HINTS = (
    "a two-column header with the seller on the left and the buyer on the right",
    "a key-value table at the top with labels in their own cells",
    "the seller's details in a footer at the bottom of the page",
    "a big title with the totals in a box on the right",
    "a compact layout with everything in a single column of paragraphs",
    "a letter style with the buyer's address block and a short note",
    "line items with a VAT column and a summary per VAT rate",
    "a header band with the invoice number and dates in a row",
)
BUSINESSES = (
    "a plumbing company invoicing a housing cooperative for repairs",
    "a software house invoicing a retailer for development hours and a licence",
    "a wholesaler of office supplies invoicing an accounting firm",
    "a transport company invoicing a manufacturer for several deliveries",
    "a marketing agency invoicing a hotel for a campaign, with a deposit already paid",
    "a bakery supplier invoicing a café chain for ingredients at two VAT rates",
    "a freelance translator invoicing a law firm",
    "an IT hardware reseller invoicing a school, with a discount line",
    "a cleaning company invoicing an office building for a month of service",
    "an electrician invoicing a private company for materials and labour",
)


def seed_of(role: str, lang: str, i: int) -> int:
    return zlib.crc32(f"{lang}-{i}".encode()) + (0 if role == "test" else 10**9)


def identifiers(lang: str, rng: random.Random) -> dict[str, str]:
    """The VAT numbers and IBAN the LLM is given, the first draws from the invoice's seed."""
    country = COUNTRY[lang]
    seller = make_vat(country, rng)
    # a buyer abroad is in one of the six countries of LANGUAGES, not those of locale_data, which
    # the LLM writes no invoices for: `given` must draw what the committed invoices were given
    abroad = [COUNTRY[k] for k in LANGUAGES]
    buyer = make_vat(country if rng.random() < 0.8 else rng.choice(abroad), rng)
    return {"SELLER_VAT": seller, "BUYER_VAT": buyer, "IBAN": make_iban(country, rng)}


def given(row_id: str) -> dict[str, str]:
    """The identifiers the invoice with this id ("train-pl-07") was given."""
    role, lang, i = row_id.split("-")
    return identifiers(lang, random.Random(seed_of(role, lang, int(i))))


def prompt(lang: str, business: str, ids: dict[str, str], seed: int, hint: str = "") -> str:
    fields = ", ".join(LABELS)
    return f"""Write one complete, realistic invoice as an HTML document in {LANGUAGE_NAMES[lang]}:
{business}. Invent the company names, addresses, invoice number, dates, line items, quantities,
prices and any notes, the way a real small business in that country would write them, in a
layout of your own design (inline CSS, tables are fine){f"; use {hint}" if hint else ""}. Make the sums correct: net + VAT = total.
Use exactly these identifiers:
- seller's VAT number: {ids["SELLER_VAT"]}
- buyer's VAT number: {ids["BUYER_VAT"]}
- seller's IBAN: {ids["IBAN"]}

Wrap the value (only the value, no label, no currency sign) of each of these fields, wherever it
appears, in <span data-f="FIELD">...</span>, with FIELD one of: {fields}.
SELLER and BUYER are the company names; NET, VAT and TOTAL are the invoice's net sum, VAT sum and
total to pay (not line amounts); ISSUE_DATE and DUE_DATE are the invoice date and the payment
due date. Mark nothing else. Variation seed: {seed}.

Answer with the HTML document only."""


def clean(text: str) -> str | None:
    m = re.search(r"<!doctype html.*</html>|<html.*</html>", text, re.S | re.I)
    if not m:
        return None
    html = m.group(0)
    marked = set(re.findall(r'data-f="([A-Z_]+)"', html))
    return html if {"SELLER", "NUMBER", "TOTAL", "IBAN"} <= marked <= set(LABELS) else None


def generate(
    lang: str, i: int, model: str, client: httpx.Client, role: str = "test"
) -> dict[str, str] | None:
    seed = seed_of(role, lang, i)
    rng = random.Random(seed)
    ids = identifiers(lang, rng)
    businesses = BUSINESSES if role == "test" else TRAIN_BUSINESSES
    business = businesses[(i + LANGUAGES.index(lang) * 7) % len(businesses)]
    hint = "" if role == "test" else LAYOUT_HINTS[rng.randrange(len(LAYOUT_HINTS))]
    for attempt in range(ATTEMPTS):
        response = client.post(
            OLLAMA,
            json={
                "model": model,
                "prompt": prompt(lang, business, ids, seed, hint),
                "stream": False,
                **({"think": "low"} if model.startswith("gpt-oss") else {}),
                "options": {
                    "temperature": 0.9,
                    "seed": seed + attempt,
                    "num_ctx": 16384,
                    "num_predict": 12000,
                },
            },
        )
        response.raise_for_status()
        html = clean(response.json()["response"])
        if html:
            return {"id": f"{role}-{lang}-{i:02d}", "lang": lang, "layout": "llm", "html": html}
        print(f"{lang} {i}: attempt {attempt + 1} gave no usable HTML")
    return None


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("role", choices=("test", "train"))
    p.add_argument("--per-language", type=int, default=10)
    p.add_argument("--model", default="gpt-oss:20b")
    a = p.parse_args(argv)
    out = Path("data/llm-train/html.jsonl" if a.role == "train" else "data/test/html.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        lines = out.read_text("utf-8").splitlines()
        whole = [line for line in lines if line.endswith("}")]
        if len(whole) < len(lines):  # a run stopped mid-write: drop the half line
            out.write_text("".join(line + "\n" for line in whole), "utf-8", newline="\n")
        done = {json.loads(line)["id"] for line in whole}
    with httpx.Client(timeout=1800) as client, out.open("a", encoding="utf-8", newline="\n") as f:
        for i in range(a.per_language):
            for lang in LANGUAGES:
                if f"{a.role}-{lang}-{i:02d}" in done:
                    continue
                row = generate(lang, i, a.model, client, a.role)
                if row:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    print(row["id"])


if __name__ == "__main__":
    main()
