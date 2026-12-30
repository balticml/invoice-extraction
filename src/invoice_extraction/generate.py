"""Made-up invoices as HTML, ready for `scripts/render.mjs`.

    invoice-generate --per-language 600 --out data/html/train.jsonl --seed 1
    invoice-generate --per-language 600 --out data/html/composed.jsonl --seed 4 --layouts composed

Writes {"id", "lang", "layout", "html"} lines, the languages and layouts in turn. A different
seed gives a different set (validation and test use their own seeds); the same seed gives the
same set only with PYTHONHASHSEED=0 in the environment, as the Italian city names Faker draws
follow Python's string hashing. Nothing describes a real business: names and addresses come from
Faker, identifiers are random with valid check digits.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.compose import render_composed
from invoice_extraction.invoice import ALL_LANGUAGES, LANGUAGES, make_invoice
from invoice_extraction.layouts import LAYOUTS, render_html


def generate(
    per_language: int,
    seed: int,
    prefix: str,
    layouts: list[str] | None = None,
    languages: tuple[str, ...] = LANGUAGES,
) -> list[dict[str, str]]:
    """`layouts`: the families of `layouts.py` and "composed" (`compose.py`), in turn."""
    rng = random.Random(seed)
    layouts = layouts or list(LAYOUTS)
    out = []
    for i in range(per_language):
        for lang in languages:
            layout = layouts[(i + languages.index(lang)) % len(layouts)]
            inv = make_invoice(lang, rng)
            out.append(
                {
                    "id": f"{prefix}-{lang}-{i:05d}",
                    "lang": lang,
                    "layout": layout,
                    "html": render_composed(inv, rng)
                    if layout == "composed"
                    else render_html(inv, layout, rng),
                }
            )
    return out


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("--per-language", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--layouts", nargs="+", choices=[*LAYOUTS, "composed"])
    p.add_argument("--languages", nargs="+", choices=ALL_LANGUAGES, help="default: the first six")
    a = p.parse_args(argv)
    rows = generate(a.per_language, a.seed, a.out.stem, a.layouts, tuple(a.languages or LANGUAGES))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(rows)} invoices -> {a.out}")


if __name__ == "__main__":
    main()
