"""The real-layout test set: invoicing tools' PDFs, their text and every field's printed value.

    node scripts/realset/pdf2text.mjs data/real/pdf-text.jsonl data/real/*/*.pdf
    node scripts/realset/attachments.mjs data/real/zugferd-xml.jsonl data/real/ferd/*.pdf data/real/mustang/*.pdf
    uv run python scripts/realset/label.py
    uv run python scripts/realset/label.py --train data/real-train data/text/tools

Values come from the tool that made the invoice (the JSON next to a Dolibarr or Odoo PDF, read
back from the tool after posting) or from the e-invoice XML a ZUGFeRD / Factur-X PDF carries, never
from reading the PDF by hand. A field counts only where the page prints it: a name or number
found in the text (whitespace, case and, for identifiers, spaces and dots aside), an amount or a
date in any form that equals the value ("07.11.2026", "7 novembre 2026"); the forms found are the
accepted answers. Writes data/real/text.jsonl. With `--train <dir> <out>`: training rows from the
tool exports in `<dir>` (its own `pdf-text.jsonl`), with a span wherever a value is printed, to
`<out>-train.jsonl` and `<out>-validation.jsonl`.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
import zlib
from datetime import date
from decimal import Decimal
from pathlib import Path

from invoice_extraction.fields import LABELS, compact
from invoice_extraction.metrics import amount
from invoice_extraction.review import AMOUNT_ANY

REAL = Path("data/real")
NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}
MONTHS = {
    "de": "januar februar märz april mai juni juli august september oktober november dezember",
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    "en": "january february march april may june july august september october november december",
}
NUMERIC_DATE = re.compile(
    r"(?<!\d)(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?!\d)|(?<!\d)(\d{1,2})[-./](\d{1,2})[-./](\d{2,4})(?!\d)"
)
TEXT_DATE = re.compile(r"(?<!\d)(\d{1,2})\.?\s+(?:de\s+)?([^\W\d_]+)\.?\s+(?:de\s+)?(\d{4})(?!\d)")


def from_xml(xml: str) -> dict[str, str]:
    """The fields of a Cross Industry Invoice (ZUGFeRD 2 / Factur-X)."""
    root = ET.fromstring(xml)

    def text(path: str) -> str | None:
        node = root.find(path, NS)
        return node.text.strip() if node is not None and node.text else None

    def day(path: str) -> str | None:
        v = text(path)
        return f"{v[:4]}-{v[4:6]}-{v[6:8]}" if v and len(v) == 8 else None

    agreement = ".//ram:ApplicableHeaderTradeAgreement"
    settlement = ".//ram:ApplicableHeaderTradeSettlement"
    total = f"{settlement}/ram:SpecifiedTradeSettlementHeaderMonetarySummation"
    out = {
        "SELLER": text(f"{agreement}/ram:SellerTradeParty/ram:Name"),
        "SELLER_VAT": text(f"{agreement}/ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='VA']"),
        "BUYER": text(f"{agreement}/ram:BuyerTradeParty/ram:Name"),
        "BUYER_VAT": text(f"{agreement}/ram:BuyerTradeParty/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='VA']"),
        "NUMBER": text("rsm:ExchangedDocument/ram:ID"),
        "ISSUE_DATE": day("rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString"),
        "DUE_DATE": day(f"{settlement}/ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString"),
        "NET": text(f"{total}/ram:TaxBasisTotalAmount"),
        "VAT": text(f"{total}/ram:TaxTotalAmount"),
        "TOTAL": text(f"{total}/ram:GrandTotalAmount"),
        "IBAN": text(f"{settlement}/ram:SpecifiedTradeSettlementPaymentMeans/ram:PayeePartyCreditorFinancialAccount/ram:IBANID"),
    }  # fmt: skip
    return {k: v for k, v in out.items() if v}


def dates_in(text: str) -> dict[str, list[str]]:
    """Every date the text prints, ISO date to the forms it is printed in."""
    found: dict[str, list[str]] = {}
    for m in NUMERIC_DATE.finditer(text):
        if m.group(1):
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            d, mo, y = int(m.group(4)), int(m.group(5)), int(m.group(6))
            y += 2000 if y < 100 else 0
        try:
            found.setdefault(date(y, mo, d).isoformat(), []).append(m.group(0))
        except ValueError:
            continue
    for m in TEXT_DATE.finditer(text):
        name = m.group(2).lower()
        for months in MONTHS.values():
            names = months.split()
            if name in names:
                try:
                    iso = date(int(m.group(3)), names.index(name) + 1, int(m.group(1))).isoformat()
                except ValueError:
                    continue
                found.setdefault(iso, []).append(m.group(0))
    return found


def on_page(label: str, value: str, text: str, dates: dict[str, list[str]]) -> list[str]:
    """The forms in which the page prints `value`; empty when it does not print it."""
    if label in ("ISSUE_DATE", "DUE_DATE"):
        return sorted(set(dates.get(value, [])))
    if label in ("NET", "VAT", "TOTAL"):
        want = Decimal(value).quantize(Decimal("0.01"))
        return sorted({m.group(0) for m in AMOUNT_ANY.finditer(text) if amount(m.group(0)) == want})
    if label in ("SELLER_VAT", "BUYER_VAT", "IBAN"):
        return [value] if compact(value) in compact(text) else []
    flat = re.sub(r"\s+", " ", text).lower()
    return [value] if re.sub(r"\s+", " ", value).lower() in flat else []


def occurrences(label: str, forms: list[str], text: str) -> list[tuple[int, int]]:
    """Every place the page prints the value, in any of its printed forms."""
    if label in ("NET", "VAT", "TOTAL"):
        want = {amount(f) for f in forms}
        return [
            (m.start(), m.end()) for m in AMOUNT_ANY.finditer(text) if amount(m.group(0)) in want
        ]
    if label in ("SELLER_VAT", "BUYER_VAT", "IBAN"):
        chars = [re.escape(c) for c in compact(forms[0])]
        pattern = r"[\s.\-]*".join(chars)
    else:  # names, numbers and dates as printed, any whitespace between their words
        pattern = "|".join(r"\s+".join(map(re.escape, f.split())) for f in forms)
    return [(m.start(), m.end()) for m in re.finditer(pattern, text, re.I)]


def train(directory: Path, out: Path, validation_share: int = 10) -> None:
    """Training rows from tool exports (PDF + values JSON): spans wherever a value is printed.

    A tenth of the invoices (by id) goes to `<out>-validation.jsonl`.
    """
    texts = {
        json.loads(line)["id"]: json.loads(line)["text"]
        for line in (directory / "pdf-text.jsonl").read_text("utf-8").splitlines()
    }
    splits: dict[str, list[str]] = {"train": [], "validation": []}
    for meta_path in sorted(directory.glob("*/*.json")):
        meta = json.loads(meta_path.read_text("utf-8"))
        text = texts[meta["id"]]
        dates = dates_in(text)
        spans: list[tuple[int, int, str]] = []
        values = {}
        for label, value in meta["values"].items():
            forms = on_page(label, str(value), text, dates)
            if not forms:
                continue
            values[label] = forms
            for a, b in occurrences(label, forms, text):
                if not any(a < y and x < b for x, y, _ in spans):
                    spans.append((a, b, label))
        row = {
            "id": meta["id"], "lang": meta["lang"], "layout": f"{meta['tool']}:{meta['layout']}",
            "text": text, "spans": sorted(spans), "values": values,
        }  # fmt: skip
        split = "validation" if zlib.crc32(meta["id"].encode()) % validation_share == 0 else "train"
        splits[split].append(json.dumps(row, ensure_ascii=False))
    for split, rows in splits.items():
        path = out.with_name(f"{out.name}-{split}.jsonl")
        path.write_text("".join(r + "\n" for r in rows), "utf-8", newline="\n")
        print(f"{len(rows)} -> {path}")


def main() -> None:
    texts = {
        json.loads(line)["id"]: json.loads(line)["text"]
        for line in (REAL / "pdf-text.jsonl").read_text("utf-8").splitlines()
    }
    xmls = {
        json.loads(line)["id"]: json.loads(line)["xml"]
        for line in (REAL / "zugferd-xml.jsonl").read_text("utf-8").splitlines()
    }
    rows, dropped = [], {}
    for pdf in sorted(REAL.glob("*/*.pdf")):
        source, doc_id = pdf.parent.name, pdf.stem
        meta_path = pdf.with_suffix(".json")
        if meta_path.exists():
            meta = json.loads(meta_path.read_text("utf-8"))
            values, lang, tool, layout = meta["values"], meta["lang"], meta["tool"], meta["layout"]
        elif xmls.get(doc_id):
            values, lang, tool, layout = from_xml(xmls[doc_id]), "de", source, "zugferd"
        else:
            dropped[doc_id] = "no values"
            continue
        text = texts[doc_id]
        dates = dates_in(text)
        printed = {k: on_page(k, str(v), text, dates) for k, v in values.items() if k in LABELS}
        # a date in a form the tool is known to print it in (its JSON's "printed")
        flat = " ".join(text.split())
        for k, form in (meta.get("printed", {}) if meta_path.exists() else {}).items():
            if not printed.get(k) and " ".join(form.split()) in flat:
                printed[k] = [form]
        missing = sorted(k for k, forms in printed.items() if not forms)
        row = {
            "id": f"{source}-{doc_id}" if not doc_id.startswith(source) else doc_id,
            "lang": lang, "tool": tool, "layout": layout, "text": text, "spans": [],
            "values": {k: forms for k, forms in printed.items() if forms},
            "not_printed": missing,
        }  # fmt: skip
        rows.append(row)
    out = REAL / "text.jsonl"
    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    out.write_text(lines, "utf-8", newline="\n")
    fields = sum(len(r["values"]) for r in rows)
    print(f"{len(rows)} invoices, {fields} fields printed -> {out}; dropped {dropped}")
    for r in rows:
        if r["not_printed"]:
            print(f"  {r['id']}: not on the page: {', '.join(r['not_printed'])}")


if __name__ == "__main__":
    import sys

    if sys.argv[1:2] == ["--train"]:
        train(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
