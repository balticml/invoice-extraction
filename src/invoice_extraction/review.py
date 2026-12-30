"""What the widget shows: an invoice or not, and each field's value or "not sure".

`web/review.js` does the same, case for case (tests/fields_cases.json).

    checks       the check marks beside the values shown: check digits and net + VAT = total

    is_invoice   a VAT invoice says so near the top ("Faktura", "Invoice", "Rechnung", ...) and has
                 VAT lines; a bill for a contract of mandate, a receipt, a quote, a delivery note, a
                 pro forma or a reminder is not one, and nothing is read from it
    repair       a span grown to the whole amount, date, IBAN or VAT number it is a piece of
                 ("960,00" in "15 960,00", "r" after "12.03.2026", an IBAN cut after its prefix)
    review       per field the value, or None and why it is not shown: the model was not sure
                 enough, check digits fail, a date that is not a date, an invoice number that is a
                 date, sums that do not add up, the same company as seller and buyer
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from invoice_extraction.fields import (
    IBAN_LENGTH,
    Span,
    compact,
    iban_valid,
    vat_check,
    vat_proven,
    vat_valid,
)
from invoice_extraction.locales import LOCALES
from invoice_extraction.metrics import amount
from invoice_extraction.rules import DATE, VAT, identifiers, valid_part

AMOUNTS = ("NET", "VAT", "TOTAL")
DATES = ("ISSUE_DATE", "DUE_DATE")

# a whole amount: digits grouped by thousands (space, no-break or narrow no-break space, dot or
# comma) or not, with or without two decimals; not inside a longer number
AMOUNT_ANY = re.compile(
    r"(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+|\d+)(?:[.,]\d{2})?(?!\d|[.,]\d)"
)
# an IBAN with a space after its country code, or without the code: "PL 61 1090 ...", "61 1090 ..."
IBAN_LOOSE = re.compile(r"(?<![^\W_])(?:[A-Z]{2} ?)?\d{2}(?: ?[A-Z0-9]{2,4}){3,8}(?![^\W_])")
YEAR_NEAR_DAY = re.compile(
    r"\d{1,2}\D{1,20}(?:19|20)\d{2}(?!\d)|(?<!\d)(?:19|20)\d{2}\D{1,20}\d{1,2}"
)

TOP_LINES = 12  # the title of a document is in its first lines
# the words of the first six languages here, the others' from locale_data/ (web/locale_words.js
# is the same lists, written by scripts/locale_words.py)
REVIEW_WORDS = {k: [w for loc in LOCALES.values() for w in loc["review"][k]] for k in
                 ("invoice_words", "not_invoice_words", "never_invoice", "vat_words")}  # fmt: skip


def _any(words: list[str]) -> str:
    """Words as alternatives; a stem shorter than five letters only at the start of a word."""
    return "|".join(
        (r"(?<![^\W_])" if len(w) < 5 else "") + re.escape(w)
        for w in sorted(set(words), key=lambda w: (-len(w), w))
    )


# ("?" in the two classes: the letter of "faktūra" or "sąskaita" a PDF font failed to map)
INVOICE_WORDS = re.compile(
    r"fakt[uū?]r|invoice|rechnung|factur|s[ą?]skait|" + _any(REVIEW_WORDS["invoice_words"]), re.I
)
NOT_INVOICE_WORDS = re.compile(
    r"pro[ -]?forma|rachunek|umow[ay] zlecenia|umow[ay] o dzieło|paragon|wezwanie do zapłaty|"
    r"potwierdzenie zamówienia|oferta|"
    r"receipt|quotation|(?<!\w)quote(?!\w)|delivery note|order confirmation|payslip|"
    r"statement of account|"
    r"quittung|kassenbon|angebot|kostenvoranschlag|lieferschein|auftragsbestätigung|mahnung|"
    r"(?<!\w)devis(?!\w)|bon de livraison|(?<!\w)reçu(?!\w)|ticket de caisse|"
    r"presupuesto|albarán|recibo|"
    r"kvitas|pasiūlymas|važtaraštis|" + _any(REVIEW_WORDS["not_invoice_words"]),
    re.I,
)
NEVER_INVOICE = re.compile(
    r"pro[ -]?forma|umow[ay] zlecenia|umow[ay] o dzieło|" + _any(REVIEW_WORDS["never_invoice"]),
    re.I,
)
VAT_WORDS = re.compile(
    r"(?<![^\W_])(?:VAT|MwSt|USt|TVA|IVA|PVM|"
    + "|".join(map(re.escape, sorted(set(REVIEW_WORDS["vat_words"]))))
    + r")(?![^\W_])|\d\s?%",
    re.I,
)


def is_invoice(text: str) -> tuple[bool, str]:
    """Whether `text` reads as a VAT invoice; if not, why ("title", "no invoice word", "no VAT")."""
    top = "\n".join(text.split("\n")[:TOP_LINES])
    yes, no = INVOICE_WORDS.search(top), NOT_INVOICE_WORDS.search(top)
    # the document names itself first: "Rechnung ... Lieferschein-Nr." is an invoice, "Lieferschein
    # ... Rechnung folgt" is not; a pro forma or a bill for a contract never is
    if NEVER_INVOICE.search(top) or (no and (not yes or no.start() < yes.start())):
        return False, "title"
    if not INVOICE_WORDS.search(text):
        return False, "no invoice word"
    if not VAT_WORDS.search(text):
        return False, "no VAT"
    return True, ""


def iban_ok(value: str) -> bool:
    """Check digits of an IBAN, also of one written without its country code ("61 1090 ...").

    Without the code, each country whose IBANs have that length is tried.
    """
    v = compact(value)
    if iban_valid(v):
        return True
    if not re.fullmatch(r"\d{2}[A-Z0-9]+", v):
        return False
    return any(n == len(v) + 2 and iban_valid(c + v) for c, n in IBAN_LENGTH.items())


def _overlapping(pattern: re.Pattern[str], text: str, a: int, b: int) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in pattern.finditer(text) if m.start() < b and a < m.end()]


def _valid_within(
    pattern: re.Pattern[str], text: str, s: Span, valid: Callable[[str], bool]
) -> tuple[int, int] | None:
    """The valid identifier inside a pattern match that touches the span."""
    for ma, mb in _overlapping(pattern, text, s.start, s.end):
        part = valid_part(text[ma:mb], valid)
        if part:
            a = ma + text[ma:mb].index(part)
            return a, a + len(part)
    return None


def repair(text: str, spans: Sequence[Span]) -> list[Span]:
    """Each span grown to the whole value it is a piece of.

    A date span reaches back over a few characters ("12.03.2026 r" from "r"); one with no date
    near it stays as it is, and so does an identifier with none that passes its check digits.
    """
    out = []
    for s in spans:
        a, b = s.start, s.end
        if s.label in AMOUNTS:
            for ma, mb in _overlapping(AMOUNT_ANY, text, a, b):
                a, b = min(a, ma), max(b, mb)
        elif s.label in DATES:
            # the date the span is in; else one just before it ("12.03.2026 r" from "r")
            dates = _overlapping(DATE, text, a, b) or _overlapping(DATE, text, max(0, a - 3), b)
            if dates:
                a, b = dates[0]
        elif s.label == "IBAN":
            a, b = _valid_within(IBAN_LOOSE, text, s, iban_ok) or (a, b)
        elif s.label in ("SELLER_VAT", "BUYER_VAT"):
            a, b = _valid_within(VAT, text, s, vat_valid) or (a, b)
        out.append(Span(a, b, s.label))
    return out


@dataclass(frozen=True)
class Field:
    value: str | None  # None when not shown, except "role": the name read, not known whose it is
    why: str = ""  # "", "unsure", "check digits", "not a date", "a date", "sums", "same", "role"
    confidence: float = 0.0


def first_scored(
    text: str, spans: Sequence[Span], confidence: Sequence[float]
) -> dict[str, tuple[str, float]]:
    """The first value of each field in reading order, with the lowest confidence of its pieces.

    Pieces with only whitespace between them are joined, as in metrics.first_values.
    """
    out: dict[str, tuple[str, float]] = {}
    last: dict[str, int] = {}
    for s, c in sorted(zip(spans, confidence, strict=True), key=lambda x: x[0]):
        if s.label not in out:
            out[s.label], last[s.label] = (text[s.start : s.end], c), s.end
        elif last[s.label] <= s.start and not text[last[s.label] : s.start].strip():
            v, c0 = out[s.label]
            out[s.label] = (f"{v} {text[s.start : s.end]}", min(c0, c))
            last[s.label] = s.end
    return out


def is_date(value: str) -> bool:
    """A numeric date, or a day and a year with a month between them ("7 listopada 2026")."""
    return bool(DATE.search(value) or YEAR_NEAR_DAY.search(value))


def _same_name(a: str, b: str) -> bool:
    return re.sub(r"\W+", "", a).lower() == re.sub(r"\W+", "", b).lower()


def _same_id(a: str, b: str) -> bool:
    return compact(a) == compact(b)


def _mark(out: dict[str, Field], label: str, why: str) -> None:
    f = out[label]
    out[label] = Field(f.value, why, f.confidence)


def _shown(out: dict[str, Field], label: str) -> str | None:
    f = out.get(label)
    return f.value if f is not None and f.why == "" else None


Run = tuple[str, int, int, str, float]  # label, start, end, value, confidence


def runs(text: str, spans: Sequence[Span], confidence: Sequence[float]) -> list[Run]:
    """Every value the model marked, in reading order, with the lowest confidence of its pieces.

    Pieces of one field with only whitespace between them are joined, as `first_scored` does.
    """
    out: list[Run] = []
    last: dict[str, int] = {}  # the index in `out` of each field's latest value
    for s, c in sorted(zip(spans, confidence, strict=True), key=lambda x: x[0]):
        i = last.get(s.label)
        if i is not None and out[i][2] <= s.start and not text[out[i][2] : s.start].strip():
            label, a, _, v, c0 = out[i]
            out[i] = (label, a, s.end, f"{v} {text[s.start : s.end]}", min(c0, c))
        else:
            last[s.label] = len(out)
            out.append((s.label, s.start, s.end, text[s.start : s.end], c))
    return out


def _bare(s: str) -> str:
    return re.sub(r"[\W_]+", "", s).lower()


ROLES: dict[str, list[str]] = json.loads(Path(__file__).with_name("roles.json").read_text("utf-8"))
ROLE_OF = {w: role for role, words in ROLES.items() for w in words}
ROLE_WORD = re.compile(
    r"(?<![^\W_])(?:"
    + "|".join(map(re.escape, sorted(ROLE_OF, key=lambda w: (-len(w), w))))
    + r")(?![^\W_])",
    re.I,
)
HEADING_REACH = 300  # characters before the first name where a row of headings may stand


def _places(text: str, value: str) -> list[int]:
    """Where `value` is printed, any whitespace between its words."""
    pattern = r"\s+".join(map(re.escape, value.split()))
    return [m.start() for m in re.finditer(pattern, text)] if pattern else []


OWNER_REACH = 400  # characters: a party's block, name to VAT number


def _owner(text: str, value: str, names: dict[str, str | None]) -> str | None:
    """The party whose name is printed nearest before `value`, within OWNER_REACH characters."""
    at = text.find(value)
    best, where = None, -1
    for label, name in names.items():
        for start in _places(text[:at], name or "") if at > 0 else ():
            if start > where and at - start <= OWNER_REACH:
                best, where = label, start
    return best


CUE_LETTERS = 5  # a role word this long says whose a number on its line is
FOOT_LINES = 3  # the last lines of a page: the seller's footer
PREFIXED = re.compile(r"(?<![^\W_])[A-Z]{2}\s?\d[\d \-]{5,12}[\dA-Z](?:B\d{2})?(?![^\W_])")


def _whose(
    text: str, value: str, names: dict[str, str | None], foot: bool
) -> tuple[str | None, bool]:
    """The party a VAT number is printed as belonging to, and whether the page says so itself.

    The page says so by a role word before the number on its line ("USt-IdNr. Kunde:"), or by
    printing it in the footer (`foot`), where the seller's stands; else it is the company named
    nearest above it, which side-by-side blocks read line by line can get wrong.
    """
    at = max(text.find(value), 0)
    # (a short word like "de" or "to" is a role only as a heading, not inside a line)
    line = text[text.rfind("\n", 0, at) + 1 : at]
    roles = [w for w in ROLE_WORD.findall(line) if len(w) >= CUE_LETTERS]
    if roles:
        return ROLE_OF[roles[-1].lower()].upper(), True
    if foot:
        return "SELLER", True
    return _owner(text, value, names), False


def _other_vat_beside(text: str, value: str, names: dict[str, str | None]) -> bool:
    """Whether another VAT number is printed with no company name between it and `value`."""
    at = text.find(value)
    for m in PREFIXED.finditer(text):
        other = m.group(0)
        if at < 0 or compact(other) == compact(value) or len(compact(other)) > 14:  # (an IBAN)
            continue
        if vat_check(other) is False:
            continue
        a, b = sorted((at, m.start()))
        if not any(n and _places(text[a:b], n) for n in names.values()):
            return True
    return False


def _vat_owners(text: str, out: dict[str, Field]) -> None:
    """Each VAT number given to the party the page prints it for, in place.

    Both read: they change places when the page gives each to the other party, or says so of
    one and not the contrary of the other. One read, another printed beside it with no company
    name between them: whose it is cannot be told, and it is not shown.
    """
    names = {k: _shown(out, k) for k in ("SELLER", "BUYER")}
    if not (names["SELLER"] and names["BUYER"]):
        return
    vats = {k: v for k in ("SELLER_VAT", "BUYER_VAT") if (v := _shown(out, k)) is not None}
    total = _shown(out, "TOTAL")
    # the footer: the last lines, below the totals, no company named between the totals and it
    below = text.rfind(total) if total else -1
    foot = {
        k: 0 <= below < text.find(v)
        and text.count("\n", text.find(v)) < FOOT_LINES
        and not any(_places(text[below : text.find(v)], n or "") for n in names.values())
        for k, v in vats.items()
    }
    one_foot = sum(foot.values()) == 1  # both there: a list of numbers, not a footer
    whose = {k: _whose(text, v, names, one_foot and foot[k]) for k, v in vats.items()}
    crossed = {k for k, (party, _) in whose.items() if party is not None and party + "_VAT" != k}
    stays = any(said and k not in crossed for k, (_, said) in whose.items())
    crosses = any(said and k in crossed for k, (_, said) in whose.items())
    if len(vats) == 2 and not stays and (len(crossed) == 2 or crosses):
        out["SELLER_VAT"], out["BUYER_VAT"] = out["BUYER_VAT"], out["SELLER_VAT"]
    elif len(vats) == 1:
        k, v = next(iter(vats.items()))
        if not whose[k][1] and _other_vat_beside(text, v, names):
            _mark(out, k, "unsure")


def _label(line: str) -> str | None:
    """The role a line is the heading of: it is only that word ("Nabywca:", "Bill to,")."""
    return ROLE_OF.get(re.sub(r"\s*[:,;.]\s*$", "", line.strip()).lower())


def _label_start(line: str, names: Sequence[str]) -> str | None:
    """The role a line starts with, the rest of it another column's ("Bill to, Invoice no. 7").

    Not when the rest holds one of the two names ("Buyer: Alpha Ltd" heads Alpha, not the line
    below it) or another role (a row of headings, `_heading_order`).
    """
    line = line.strip()
    m = ROLE_WORD.match(line)
    if not m or not re.match(r"\s*[:,]?\s+\S", line[m.end() :]):
        return None
    if ROLE_WORD.search(line, m.end()):
        return None
    rest = _bare(line[m.end() :])
    if any(_bare(n) and _bare(n) in rest for n in names):
        return None
    return ROLE_OF[m.group(0).lower()]


def _label_before(text: str, at: int, names: Sequence[str]) -> str | None:
    """The role named just before `at`: on its line ("Buyer: X"), or by the line above."""
    start = text.rfind("\n", 0, at) + 1
    if text[start:at].strip():
        return _label(text[start:at])
    if start == 0:
        return None
    above = text.rfind("\n", 0, max(0, start - 1)) + 1
    line = text[above : max(above, start - 1)]
    return _label(line) or _label_start(line, names)


def _heading_order(line: str) -> list[str] | None:
    """The roles in a row of headings ("To  From  Details"), in order.

    The row names a seller and a buyer and at most one other word; None for any other line.
    """
    found = [ROLE_OF[m.group(0).lower()] for m in ROLE_WORD.finditer(line)]
    others = re.findall(r"[^\W\d_]+", ROLE_WORD.sub(" ", line))
    if "seller" in found and "buyer" in found and len(others) <= 1:
        return list(dict.fromkeys(found))
    return None


LEADING_WORDS = re.compile(r"[^\W\d_]+(?: [^\W\d_]+)?")  # one or two words of letters


def _grown_back(text: str, value: str) -> str | None:
    """A name with the one or two words before it on its line, after any "Name:".

    The words are letters only and no heading, title or label; None when there are none.
    """
    at = _places(text, value)
    if not at:
        return None
    start = text.rfind("\n", 0, at[0]) + 1
    line = text[start : at[0]]
    if ":" not in line:  # only after a label ("Name: Kunden AG Mitte")
        return None
    head = line[line.rfind(":") + 1 :]
    words = head.strip()
    if not words or not head.endswith(" ") or not LEADING_WORDS.fullmatch(words):
        return None
    if ROLE_WORD.search(words) or INVOICE_WORDS.search(words) or VAT_WORDS.search(words):
        return None
    return f"{words} {value}"


def roles_check(text: str, seller: str, buyer: str) -> str | None:
    """What the page says of the model's seller and buyer.

    "swap": the seller is the buyer and the buyer the seller; "doubt": it says so of one only;
    "agree": it names them as the model does; None: it does not say. The page says it by a heading
    right before a name ("Buyer: X", or "Buyer" on the line above), or by a row of headings over
    the two blocks, in the order of the blocks ("To  From").
    """
    s_at, b_at = _places(text, seller), _places(text, buyer)
    if not s_at or not b_at:
        return None
    by_s = {_label_before(text, p, (seller, buyer)) for p in s_at} - {None}
    by_b = {_label_before(text, p, (seller, buyer)) for p in b_at} - {None}
    if by_s == {"buyer"} and by_b == {"seller"}:
        return "swap"
    if by_s == {"buyer"} or by_b == {"seller"}:
        return "doubt"
    if "seller" in by_s or "buyer" in by_b:
        return "agree"
    at = 0
    for line in text.split("\n"):  # the first row of headings with both names below it
        at += len(line) + 1
        order = _heading_order(line)
        s = next((p for p in s_at if p >= at), None)
        b = next((p for p in b_at if p >= at), None)
        if order and s is not None and b is not None and min(s, b) - at <= HEADING_REACH:
            return "swap" if order[0] != ("seller" if s < b else "buyer") else "agree"
    # (a name on the first line is no cue: on a layout never seen the buyer can open the page)
    return None


def _adds_up(sums: Sequence[str | None]) -> bool:
    if not all(sums):
        return False
    net, vat, total = (amount(s or "") for s in sums)
    return net is not None and vat is not None and total is not None and net + vat == total


def best_triple(
    text: str, spans: Sequence[Span], confidence: Sequence[float], threshold: float
) -> list[tuple[str, float]] | None:
    """Net, VAT and total that add up, the surest, among the amounts the model marked.

    Each at least `threshold` sure; None when no three add up. An invoice prints its total more
    than once, and a total at the top can be marked as the net: the first of each is not always
    the one.
    """
    marked: dict[str, list[tuple[str, float, Decimal]]] = {k: [] for k in AMOUNTS}
    for s, c in sorted(zip(spans, confidence, strict=True), key=lambda x: x[0]):
        value = text[s.start : s.end]
        x = amount(value)
        if s.label in marked and c >= threshold and x is not None:
            marked[s.label].append((value, c, x))
    best, score = None, -1.0
    for n in marked["NET"]:
        for v in marked["VAT"]:
            for t in marked["TOTAL"]:
                if n[2] + v[2] == t[2] and n[2] > 0 and n[1] + v[1] + t[1] > score:
                    best, score = [(n[0], n[1]), (v[0], v[1]), (t[0], t[1])], n[1] + v[1] + t[1]
    return best


def _whole_names(text: str, out: dict[str, Field], all_runs: list[Run], threshold: float) -> None:
    """Each party's name made whole, in place."""
    for label in ("SELLER", "BUYER"):  # a name cut at a line, printed whole further down
        v = _shown(out, label)
        longer = [
            r for r in all_runs
            if r[0] == label and r[4] >= threshold and v is not None
            and _bare(r[3]).startswith(_bare(v)) and len(_bare(r[3])) > len(_bare(v))
        ]  # fmt: skip
        if longer:
            out[label] = Field(
                max(longer, key=lambda r: len(_bare(r[3])))[3], "", out[label].confidence
            )
    for label in ("SELLER", "BUYER"):  # a name read without its first words on its line
        v = _shown(out, label)
        grown = _grown_back(text, v) if v else None
        if grown:
            out[label] = Field(grown, "", out[label].confidence)
    for label in ("SELLER", "BUYER"):  # a name printed twice side by side (a logo, a heading)
        words = (_shown(out, label) or "").split()
        low = [w.lower() for w in words]
        cut = next((i for i in range(1, len(words)) if low[i : 2 * i] == low[:i]), 0)
        if cut:  # "Metz AG Metz AG", "Babak and Babak and Sons": from the second start on
            out[label] = Field(" ".join(words[cut:]), "", out[label].confidence)


CENTS = re.compile(r"[.,]\d{2}$")


def _printed(text: str, x: Decimal, *, cents: bool = False) -> str | None:
    """The amount `x` as the page first prints it, if it does; `cents`: only a form with cents."""
    return next(
        (m.group(0) for m in AMOUNT_ANY.finditer(text)
         if amount(m.group(0)) == x and (not cents or CENTS.search(m.group(0)))),
        None,
    )  # fmt: skip


def _from_one_amount(text: str, out: dict[str, Field], label: str, x: Decimal | None) -> None:
    """The net or the total alone: the other two, when one pair on the page adds up with it.

    Only amounts printed with cents count, and only when no second pair fits.
    """
    printed = {
        a for m in AMOUNT_ANY.finditer(text)
        if CENTS.search(m.group(0)) and (a := amount(m.group(0))) is not None and a > 0
    }  # fmt: skip
    if x is None or x not in printed:
        return
    if label == "NET":  # VAT below the net, total above it
        pairs = [(x, y - x, y) for y in printed if y > x and y - x in printed and y - x < x]
    elif label == "TOTAL":
        pairs = [(n, x - n, x) for n in printed if n < x and x - n in printed and x - n < n]
    else:
        return
    if len(pairs) == 1:
        for k, a in zip(AMOUNTS, pairs[0], strict=True):
            if k != label:
                out[k] = Field(_printed(text, a, cents=True), "", out[label].confidence)


def _complete_amounts(text: str, out: dict[str, Field]) -> None:
    """Two of net, VAT and total shown: the third found on the page, or the two not shown.

    An invoice prints all three, so the missing one is on the page if the two are right. With
    a total, a net and VAT that add up to it are looked for among the page's amounts (a line's
    amount read as the net); a net equal to the total needs no VAT.
    """
    have = {k: amount(v) for k in AMOUNTS if (v := _shown(out, k)) is not None}
    if len(have) == 1 and None not in have.values():
        _from_one_amount(text, out, *next(iter(have.items())))
        return
    if len(have) != 2 or None in have.values():
        return
    conf = min(out[k].confidence for k in have)
    net, vat, total = have.get("NET"), have.get("VAT"), have.get("TOTAL")
    missing = next(k for k in AMOUNTS if k not in have)
    zero = Decimal(0)
    want = {"NET": (total or zero) - (vat or zero), "VAT": (total or zero) - (net or zero),
            "TOTAL": (net or zero) + (vat or zero)}[missing]  # fmt: skip
    written = _printed(text, want) if want > 0 else None
    if written:
        out[missing] = Field(written, "", conf)
    elif missing == "VAT" and net == total:
        return
    elif total is not None:  # a net and VAT on the page that add up to this total
        found = (amount(m.group(0)) for m in AMOUNT_ANY.finditer(text))
        printed = sorted({a for a in found if a is not None and 0 < a < total}, reverse=True)
        n = next((n for n in printed if total - n in printed and total - n < n), None)
        if n is None:
            for k in have:
                _mark(out, k, "sums")
        else:
            out["NET"] = Field(_printed(text, n), "", conf)
            out["VAT"] = Field(_printed(text, total - n), "", conf)
    else:
        for k in have:
            _mark(out, k, "sums")


def review(  # noqa: PLR0912 (one check per field kind, read top to bottom)
    text: str, spans: Sequence[Span], confidence: Sequence[float], threshold: float
) -> dict[str, Field]:
    """The fields as the widget shows them; `confidence` is one number (0..1) per span."""
    fixed = repair(text, spans)
    out = {
        label: Field(value, "" if conf >= threshold else "unsure", conf)
        for label, (value, conf) in first_scored(text, fixed, confidence).items()
    }
    _whole_names(text, out, runs(text, fixed, confidence), threshold)
    # the seller and the buyer as the page's headings name them
    seller, buyer = _shown(out, "SELLER"), _shown(out, "BUYER")
    verdict = roles_check(text, seller, buyer) if seller and buyer else None
    if verdict == "swap":
        out["SELLER"], out["BUYER"] = out["BUYER"], out["SELLER"]
    # an identifier the model missed or got wrong, found by its check digits instead
    found = identifiers(text)
    # (a VAT number of a shape no country has is left to the model's confidence)
    for label, check in (("SELLER_VAT", vat_check), ("BUYER_VAT", vat_check), ("IBAN", iban_ok)):
        v = _shown(out, label)
        # (an IBAN read without its country code gives way to one printed whole)
        bare = label == "IBAN" and v is not None and not iban_valid(compact(v))
        if (v is None or check(v) is not True or bare) and label in found:
            out[label] = Field(found[label], "", 1.0)
        elif v is not None and check(v) is False:
            _mark(out, label, "check digits")
    _vat_owners(text, out)
    # the page names one of the two otherwise, or names neither: who is who is not known, and
    # the model's first block as the seller is a guess (marked last, so that no number found by
    # the rules takes a place left empty)
    if verdict in ("doubt", None):
        for label in ("SELLER", "BUYER", "SELLER_VAT", "BUYER_VAT"):
            if _shown(out, label) is not None:
                _mark(out, label, "role")
    for label in DATES:
        v = _shown(out, label)
        if v is not None and not is_date(v):
            _mark(out, label, "not a date")
    # an invoice number read off a date: it is the issue or due date ("4/10/2026" alone is a
    # common number), or it has no digit at all
    v = _shown(out, "NUMBER")
    dates = {compact(f.value) for k, f in out.items() if k in DATES and f.value}
    if v is not None and (compact(v) in dates or not re.search(r"\d", v)):
        _mark(out, "NUMBER", "a date")
    for label in AMOUNTS:
        v = _shown(out, label)
        if v is not None and amount(v) is None:
            _mark(out, label, "unsure")
    sums = [_shown(out, k) for k in AMOUNTS]
    if not _adds_up(sums):  # the first of each does not add up: three others the model marked may
        best = best_triple(text, fixed, confidence, threshold)
        if best:
            for label, (v, c) in zip(AMOUNTS, best, strict=True):
                out[label] = Field(v, "", c)
            sums = [_shown(out, k) for k in AMOUNTS]
    if all(sums) and not _adds_up(sums):  # (every amount shown here is a number)
        for label in AMOUNTS:
            _mark(out, label, "sums")
    _complete_amounts(text, out)
    for a, b, same in (("SELLER", "BUYER", _same_name), ("SELLER_VAT", "BUYER_VAT", _same_id)):
        va, vb = _shown(out, a), _shown(out, b)
        if va is not None and vb is not None and same(va, vb):
            _mark(out, a if out[a].confidence < out[b].confidence else b, "same")
    # a party's name and VAT number stay with "role": the widget shows them as companies on the
    # invoice, not as seller or buyer
    return {
        k: f if f.why in ("", "role") else Field(None, f.why, f.confidence) for k, f in out.items()
    }


def shown(fields: dict[str, Field]) -> dict[str, str]:
    """The values the widget shows, for scoring."""
    return {k: f.value for k, f in fields.items() if f.value is not None and f.why == ""}


def proven(label: str, value: str) -> bool:
    """Whether check digits proved a VAT number or an IBAN: what earns the check mark.

    An IBAN whose mod 97 holds, also without its country code; a VAT number a country's
    check-digit algorithm verified. A number `review` shows because it has a shape no check
    digit guards (`fields.SHAPE_ONLY`) is not proven.
    """
    return iban_ok(value) if label == "IBAN" else vat_proven(value)


def checks(values: dict[str, str]) -> dict[str, bool | None]:
    """The check marks beside the values shown; None where a field is missing.

    Per identifier whether it is `proven`; "sums": whether net + VAT = total.
    """
    net, vat, total = (amount(values[k]) if values.get(k) else None for k in AMOUNTS)
    marks: dict[str, bool | None] = {
        k: proven(k, values[k]) if values.get(k) else None
        for k in ("SELLER_VAT", "BUYER_VAT", "IBAN")
    }
    marks["sums"] = None if net is None or vat is None or total is None else net + vat == total
    return marks


def companies(fields: dict[str, Field], text: str) -> list[tuple[str, str | None]]:
    """The companies on an invoice whose roles the page does not name, in the order printed.

    Each its name and VAT number (None when not read); empty when the page names the roles.
    """
    out = [
        (f.value, fields[vat].value if vat in fields and fields[vat].why == "role" else None)
        for label, vat in (("SELLER", "SELLER_VAT"), ("BUYER", "BUYER_VAT"))
        if (f := fields.get(label)) is not None and f.why == "role" and f.value
    ]
    if len(out) == 2 and _same_name(out[0][0], out[1][0]):  # one company read twice
        out = out[:1]
    if len(out) == 2 and out[0][1] and out[1][1] and _same_id(out[0][1], out[1][1]):
        out = [(name, None) for name, _ in out]  # one number read for both: whose is not known
    return sorted(out, key=lambda c: (_places(text, c[0]) or [len(text)])[0])
