"""The fields an invoice is read for, and the check digits that tell a number from a look-alike.

    SELLER, BUYER            company names
    SELLER_VAT, BUYER_VAT    EU VAT numbers (or a UK one), with the country's check digits
    NUMBER                   the invoice number
    ISSUE_DATE, DUE_DATE     dates as written on the invoice
    NET, VAT, TOTAL          the invoice's sums, as written (currency signs left outside)
    IBAN                     the seller's bank account

`web/fields.js` is the same code for the browser; `tests/fields_cases.json` keeps them equal.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from typing import NamedTuple

LABELS = (
    "SELLER",
    "SELLER_VAT",
    "BUYER",
    "BUYER_VAT",
    "NUMBER",
    "ISSUE_DATE",
    "DUE_DATE",
    "NET",
    "VAT",
    "TOTAL",
    "IBAN",
)


class Span(NamedTuple):
    start: int
    end: int
    label: str


# the countries an invoice is generated for or checked in: the IBAN's account part after the
# check digits ("a" a letter, "n" a digit), which gives its length
IBAN_FORMAT = {
    "GB": "aaaa" + "n" * 14, "PL": "n" * 24, "DE": "n" * 18, "FR": "n" * 23, "ES": "n" * 20,
    "LT": "n" * 16, "IT": "a" + "n" * 22, "PT": "n" * 21, "NL": "aaaa" + "n" * 10, "SE": "n" * 20,
    "DK": "n" * 14, "NO": "n" * 11, "CZ": "n" * 20, "SK": "n" * 20, "HU": "n" * 24,
    "RO": "aaaa" + "n" * 16, "HR": "n" * 17, "SI": "n" * 15, "FI": "n" * 14, "EE": "n" * 16,
    "LV": "aaaa" + "n" * 13, "BG": "aaaa" + "n" * 14, "GR": "n" * 23, "UA": "n" * 25,
    "AT": "n" * 16, "BE": "n" * 12, "IE": "aaaa" + "n" * 14, "LU": "n" * 16,
}  # fmt: skip
IBAN_LENGTH = {c: 4 + len(f) for c, f in IBAN_FORMAT.items()}


def compact(text: str) -> str:
    return re.sub(r"[\s.\-]", "", text).upper()


def _mod97(digits: str) -> int:
    rest = 0
    for ch in digits:
        rest = (rest * 10 + int(ch)) % 97
    return rest


def _iban_digits(iban: str) -> str:
    moved = iban[4:] + iban[:4]
    return "".join(str(int(ch, 36)) for ch in moved)


def iban_valid(text: str) -> bool:
    iban = compact(text)
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", iban):
        return False
    if IBAN_LENGTH.get(iban[:2], len(iban)) != len(iban):
        return False
    return _mod97(_iban_digits(iban)) == 1


def make_iban(country: str, rng: random.Random) -> str:
    """An IBAN of `country` with valid check digits.

    A digit is drawn for every place, then the letters: the order `llm_invoices.given` needs to
    draw again the IBANs the committed LLM-written invoices were given.
    """
    places = IBAN_FORMAT[country]
    drawn = [rng.choice("0123456789") for _ in places]
    for i, kind in enumerate(places):
        if kind == "a":
            drawn[i] = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    body = "".join(drawn)
    check = 98 - _mod97(_iban_digits(f"{country}00{body}"))
    return f"{country}{check:02d}{body}"


def _pl_nip_digit(body: str) -> int:
    return sum(int(d) * w for d, w in zip(body, (6, 5, 7, 2, 3, 4, 5, 6, 7), strict=True)) % 11


def _de_digit(body: str) -> int:
    product = 10
    for d in body:
        total = (int(d) + product) % 10 or 10
        product = (2 * total) % 11
    return (11 - product) % 10


def _fr_key(siren: str) -> int:
    return (12 + 3 * (int(siren) % 97)) % 97


def _lt_digit(body: str) -> int:
    for start in (1, 3):
        weights = [(start + i - 1) % 9 + 1 for i in range(len(body))]
        rest = sum(int(d) * w for d, w in zip(body, weights, strict=True)) % 11
        if rest != 10:
            return rest
    return 0


def _weighted(body: str, weights: tuple[int, ...]) -> int:
    return sum(int(d) * w for d, w in zip(body, weights, strict=False))


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def _mod11_10(body: str) -> int:
    """ISO 7064 MOD 11,10 (the Croatian OIB)."""
    a = 10
    for d in body:
        a = (a + int(d)) % 10 or 10
        a = (a * 2) % 11
    return (11 - a) % 10


def _fi_digit(body: str) -> int:
    r = _weighted(body, (7, 9, 10, 5, 8, 4, 2)) % 11
    return 0 if r == 0 else 11 - r


def _pt_digit(body: str) -> int:
    r = _weighted(body, (9, 8, 7, 6, 5, 4, 3, 2)) % 11
    return 0 if r < 2 else 11 - r


def _cz_digit(body: str) -> int:
    return (11 - _weighted(body, (8, 7, 6, 5, 4, 3, 2)) % 11) % 10


def _ro_digit(body: str) -> int:
    return _weighted(body.zfill(9), (7, 5, 3, 2, 1, 7, 5, 3, 2)) * 10 % 11 % 10


def _bg_digit(body: str) -> int:
    r = _weighted(body, (1, 2, 3, 4, 5, 6, 7, 8)) % 11
    return _weighted(body, (3, 4, 5, 6, 7, 8, 9, 10)) % 11 % 10 if r == 10 else r


def _el_digit(body: str) -> int:
    return _weighted(body, (256, 128, 64, 32, 16, 8, 4, 2)) % 11 % 10


def _at_digit(body: str) -> int:
    s = 0
    for i, ch in enumerate(body):
        d = int(ch) * (2 if i % 2 else 1)
        s += d // 10 + d % 10
    return (10 - (s + 4) % 10) % 10


def _no_digit(body: str) -> int:
    return (11 - _weighted(body, (3, 2, 7, 6, 5, 4, 3, 2)) % 11) % 11


def _nl_valid(b: str) -> bool:
    eleven = (_weighted(b[:8], (9, 8, 7, 6, 5, 4, 3, 2)) - int(b[8])) % 11 == 0
    # sole traders since 2020: ISO 7064 mod 97 over "NL" and the number, letters as 10..35
    return eleven or _mod97("".join(str(int(c, 36)) for c in "NL" + b)) == 1


def _gb_valid(digits: str) -> bool:
    weights = (8, 7, 6, 5, 4, 3, 2)
    total = sum(int(d) * w for d, w in zip(digits[:7], weights, strict=True)) + int(digits[7:9])
    return total % 97 in (0, 42, 55)


VAT_RULES: dict[str, tuple[str, Callable[[str], bool]]] = {  # country: (body shape, check)
    "PL": (r"\d{10}", lambda b: _pl_nip_digit(b[:9]) == int(b[9])),
    "DE": (r"\d{9}", lambda b: _de_digit(b[:8]) == int(b[8])),
    "FR": (r"\d{11}", lambda b: int(b[:2]) == _fr_key(b[2:])),
    "LT": (r"\d{9}|\d{12}", lambda b: _lt_digit(b[:-1]) == int(b[-1])),
    "GB": (r"\d{9}", _gb_valid),
    "ES": (r"[A-Z0-9]\d{7}[A-Z0-9]", lambda _: True),  # NIF/CIF: the check letter has 3 regimes
    "IT": (r"\d{11}", _luhn),
    "PT": (r"\d{9}", lambda b: _pt_digit(b[:8]) == int(b[8])),
    "NL": (r"\d{9}B\d{2}", _nl_valid),
    "BE": (r"[01]\d{9}", lambda b: 97 - int(b[:8]) % 97 == int(b[8:])),
    "SE": (r"\d{10}01", lambda b: _luhn(b[:10])),
    "DK": (r"\d{8}", lambda b: _weighted(b, (2, 7, 6, 5, 4, 3, 2, 1)) % 11 == 0),
    "NO": (r"\d{9}(?:MVA)?", lambda b: _no_digit(b[:8]) == int(b[8])),
    "FI": (r"\d{8}", lambda b: _fi_digit(b[:7]) == int(b[7])),
    "EE": (r"10\d{7}", lambda b: (10 - _weighted(b, (3, 7, 1, 3, 7, 1, 3, 7))) % 10 == int(b[8])),
    "CZ": (r"\d{8,10}", lambda b: len(b) > 8 or _cz_digit(b[:7]) == int(b[7])),  # people: 9-10
    "SK": (r"\d{10}", lambda b: int(b) % 11 == 0),
    "HU": (r"\d{8}", lambda b: (10 - _weighted(b, (9, 7, 3, 1, 9, 7, 3)) % 10) % 10 == int(b[7])),
    "RO": (r"\d{2,10}", lambda b: _ro_digit(b[:-1]) == int(b[-1])),
    "HR": (r"\d{11}", lambda b: _mod11_10(b[:10]) == int(b[10])),
    "SI": (r"[1-9]\d{7}", lambda _: True),  # shape only
    "LV": (r"\d{11}", lambda _: True),  # shape only
    "BG": (r"\d{9,10}", lambda b: len(b) == 10 or _bg_digit(b[:8]) == int(b[8])),
    "EL": (r"\d{9}", lambda b: _el_digit(b[:8]) == int(b[8])),
    "AT": (r"U\d{8}", lambda b: _at_digit(b[1:8]) == int(b[8])),
}  # fmt: skip


def vat_valid(text: str) -> bool:
    """A VAT number of a country in `VAT_RULES` whose check digits hold.

    Shape alone for ES, SI and LV. A bare ten-digit number counts as a Polish NIP, which domestic
    invoices write without "PL".
    """
    v = compact(text)
    if re.fullmatch(r"\d{10}", v):
        v = "PL" + v
    shape, check = VAT_RULES.get(v[:2], ("", lambda _: False))
    return bool(shape) and re.fullmatch(shape, v[2:]) is not None and check(v[2:])


# the bodies a rule accepts by shape alone, with no check digit that could fail: every Spanish,
# Slovenian and Latvian number, Czech ones of nine or ten digits, Bulgarian ones of ten
SHAPE_ONLY = {"ES": r".*", "SI": r".*", "LV": r".*", "CZ": r"\d{9,10}", "BG": r"\d{10}"}


def vat_proven(text: str) -> bool:
    """Whether a check-digit algorithm verified a VAT number as printed.

    With its country prefix, that country's; without one, any country's whose shape it has. A
    number `vat_check` accepts by shape alone (`SHAPE_ONLY`) is not proven.
    """
    v = compact(text)
    tries = [(v[:2], v[2:])] if v[:2] in VAT_RULES else [(c, v) for c in VAT_RULES]
    return any(
        re.fullmatch(VAT_RULES[c][0], body) is not None
        and VAT_RULES[c][1](body)
        and re.fullmatch(SHAPE_ONLY.get(c, "(?!)"), body) is None
        for c, body in tries
    )


def vat_check(text: str) -> bool | None:
    """Whether a VAT number as printed passes a check.

    With its country prefix, that country's; without one (Italy's "P.IVA 00743110157", Denmark's
    CVR), any country whose shape it has. None when no country's shape fits (a Swiss, Ukrainian or
    other number): nothing to check.
    """
    v = compact(text)
    if v[:2] in VAT_RULES:
        return vat_valid(v)
    fits = [check for shape, check in VAT_RULES.values() if re.fullmatch(shape, v)]
    return any(check(v) for check in fits) if fits else None


def make_vat(country: str, rng: random.Random) -> str:  # noqa: PLR0911 (one branch a country)
    """A VAT number of `country` with valid check digits, without separators."""

    def digits(n: int) -> str:
        return "".join(rng.choice("0123456789") for _ in range(n))

    while True:
        if country == "PL":
            body = digits(9)
            check = _pl_nip_digit(body)
            if check < 10:
                return f"PL{body}{check}"
        elif country == "DE":
            body = str(rng.randint(1, 9)) + digits(7)
            return f"DE{body}{_de_digit(body)}"
        elif country == "FR":
            siren = str(rng.randint(1, 9)) + digits(8)
            return f"FR{_fr_key(siren):02d}{siren}"
        elif country == "LT":
            body = (digits(7) if rng.random() < 0.7 else digits(10)) + "1"  # 9 or 12 digits
            return f"LT{body}{_lt_digit(body)}"
        elif country == "GB":
            body = digits(7)
            weights = (8, 7, 6, 5, 4, 3, 2)
            total = sum(int(d) * w for d, w in zip(body, weights, strict=True))
            check = (-total) % 97
            return f"GB{body}{check:02d}"
        elif country == "ES":
            return f"ES{rng.choice('ABCDEFGHJ')}{digits(7)}{rng.choice('0123456789')}"
        else:  # draw until the check holds
            prefix = "EL" if country == "GR" else country
            shape = SHAPES[prefix].replace("R", "n" * rng.randint(6, 10))
            body = "".join(rng.choice("0123456789") if ch == "n" else ch for ch in shape)
            if vat_valid(prefix + body):
                return prefix + body


# the numbers `make_vat` draws for the other countries: "n" a digit, "R" six to ten digits
SHAPES = {"IT": "n" * 11, "PT": "5" + "n" * 8, "NL": "n" * 9 + "B01", "BE": "0" + "n" * 9,
          "SE": "5" + "n" * 9 + "01", "DK": "2" + "n" * 7, "NO": "9" + "n" * 8, "FI": "2" + "n" * 7,
          "EE": "10" + "n" * 7, "CZ": "2" + "n" * 7, "SK": "20" + "n" * 8, "HU": "1" + "n" * 7,
          "RO": "1R", "HR": "n" * 11, "SI": "5" + "n" * 7, "LV": "4" + "n" * 10,
          "BG": "1" + "n" * 8,
          "EL": "0" + "n" * 8, "AT": "U" + "n" * 8}  # fmt: skip
