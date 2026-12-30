"""The LLM-written training invoices, checked by rules and filled again with new names and numbers.

    invoice-refill --fills 6

An invoice from `data/llm-train/html.jsonl` is kept when the LLM marked the fields every invoice
has (seller, buyer, number, issue date, total, IBAN), its VAT numbers and IBAN are the ones it
was given and, where all three are marked, net + VAT = total. Each kept invoice is written
`--fills` times: as it is, then with other company names (Faker), VAT numbers, IBAN and invoice
number, every whole occurrence replaced (longest first), so the model cannot learn the LLM's
favourite names. Amounts and dates stay: they must add up and keep their formats. A fill whose
marks no longer pass the checks, or whose amounts or dates changed, is left out. A tenth of the
invoices (by id) goes to validation. Writes `data/html/llm-train.jsonl` and
`data/html/llm-validation.jsonl` for `scripts/render.mjs`.
"""

from __future__ import annotations

import html as html_lib
import json
import random
import re
import zlib
from pathlib import Path

from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.fields import compact, iban_valid, make_iban, make_vat, vat_valid
from invoice_extraction.invoice import COUNTRY, faker
from invoice_extraction.llm_invoices import given
from invoice_extraction.metrics import amount

SOURCE = Path("data/llm-train/html.jsonl")
REQUIRED = {"SELLER", "BUYER", "NUMBER", "ISSUE_DATE", "TOTAL", "IBAN"}
SPAN = re.compile(r'<span data-f="([A-Z_]+)">(.*?)</span>', re.S)


def marked(html: str) -> dict[str, str]:
    """The first value marked for each field, as text: tags inside it removed, entities decoded."""
    out: dict[str, str] = {}
    for m in SPAN.finditer(html):
        out.setdefault(m.group(1), html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip())
    return out


def same_id(written: str, want: str) -> bool:
    """The same identifier, spaces aside; a Polish NIP may be written without "PL"."""
    return compact(written) in {compact(want), compact(want)[2:] if want[:2] == "PL" else ""}


def usable(values: dict[str, str], ids: dict[str, str] | None = None) -> bool:
    """Every field an invoice has, valid identifiers (the `ids` it was given, if any), sums."""
    if not set(values) >= REQUIRED:
        return False
    if any(f in values and not vat_valid(values[f]) for f in ("SELLER_VAT", "BUYER_VAT")):
        return False
    if not iban_valid(values["IBAN"]):
        return False
    if ids and any(f in values and not same_id(values[f], ids[f]) for f in ids):
        return False
    sums = [amount(values[f]) if f in values else None for f in ("NET", "VAT", "TOTAL")]
    return None in sums or sums[0] + sums[1] == sums[2]  # type: ignore[operator]


def like(old: str, new: str) -> str:
    """`new` written the way `old` was: grouped by four with spaces, or one block."""
    return " ".join(new[i : i + 4] for i in range(0, len(new), 4)) if " " in old.strip() else new


def new_number(old: str, rng: random.Random) -> str:
    """Another invoice number of the same shape: each digit drawn again, letters kept."""
    return re.sub(r"\d", lambda _: rng.choice("0123456789"), old)


KEPT = ("ISSUE_DATE", "DUE_DATE", "NET", "VAT", "TOTAL")  # must read the same after a fill


def refill(row: dict[str, str], values: dict[str, str], rng: random.Random) -> str | None:
    """The invoice with new names and numbers, or None when the fill broke a mark."""
    html = row["html"]
    fake = faker(row["lang"])
    fake.seed_instance(rng.getrandbits(32))
    country = COUNTRY[row["lang"]]
    swaps = {
        values["SELLER"]: str(fake.company()),
        values["BUYER"]: str(fake.company()),
        values["IBAN"]: like(values["IBAN"], make_iban(values["IBAN"].replace(" ", "")[:2], rng)),
        values["NUMBER"]: new_number(values["NUMBER"], rng),
    }
    for f in ("SELLER_VAT", "BUYER_VAT"):
        if f in values:
            old = values[f]
            prefix = old.replace(" ", "")[:2]
            new = make_vat(prefix if prefix in COUNTRY.values() else country, rng)
            bare = re.fullmatch(r"[\d\s-]+", old) is not None  # a NIP written without "PL"
            swaps[old] = new[2:] if bare else new
    for old in sorted((o for o in swaps if o), key=len, reverse=True):
        written = re.escape(html_lib.escape(old, quote=False))
        new = html_lib.escape(swaps[old], quote=False)
        html = re.sub(rf"(?<![^\W_]){written}(?![^\W_])", new.replace("\\", r"\\"), html)
    after = marked(html)
    if not usable(after) or any(after.get(f) != values.get(f) for f in KEPT):
        return None
    return html


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("--fills", type=int, default=6)
    a = p.parse_args(argv)
    lines = SOURCE.read_text("utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.endswith("}")]  # a run may still be writing
    out: dict[str, list[dict[str, str]]] = {"llm-train": [], "llm-validation": []}
    kept = broken = 0
    for row in rows:
        values = marked(row["html"])
        if not usable(values, given(row["id"])):
            continue
        kept += 1
        split = "llm-validation" if zlib.crc32(row["id"].encode()) % 10 == 0 else "llm-train"
        rng = random.Random(row["id"])
        for k in range(a.fills):
            html = row["html"] if k == 0 else refill(row, values, rng)
            if html is None:
                broken += 1
                continue
            out[split].append(
                {"id": f"{row['id']}-{k}", "lang": row["lang"], "layout": "llm", "html": html}
            )
    for name, items in out.items():
        path = Path(f"data/html/{name}.jsonl")
        with path.open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in items)
    print(
        f"{kept} of {len(rows)} invoices kept, {broken} fills left out; "
        + ", ".join(f"{k}: {len(v)}" for k, v in out.items())
    )


if __name__ == "__main__":
    main()
