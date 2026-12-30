"""The sets cut from the labelled exports: each tool's test set and the five-example splits.

    uv run python scripts/realset/splits.py

Reads data/real/text.jsonl and data/text/tools-train.jsonl (scripts/realset/label.py). Writes

    data/real/<tool>-test.jsonl    a tool's invoices (ferd-all.jsonl for the FeRD samples)
    data/real/ninja-dev.jsonl      Invoice Ninja's five development designs; ninja-test.jsonl
                                   holds the six others
    data/text/<tool>-train.jsonl   Dolibarr's and Odoo's training invoices, and
    data/text/<tool>5-train.jsonl  five of them, drawn with a fixed seed (configs/loto/)
    data/real/<tool>-held.jsonl    the FeRD samples and Fakturownia's invoices without the five
                                   of data/text/<tool>5-train.jsonl, when that file is there
"""

from __future__ import annotations

import json
import random
from pathlib import Path

REAL, TEXT = Path("data/real"), Path("data/text")
TRAINED = ("dolibarr", "odoo")  # tools with training invoices of their own
TESTS = {"igen": "igen-test", "invoiceshelf": "invoiceshelf-test", "mustang": "mustang-test",
         "fakturownia": "fakturownia-test", "ferd": "ferd-all"}  # fmt: skip
NINJA_DEV = {"Calm", "Elegant", "Hipster", "Playful", "Tech"}
HELD = ("ferd", "fakturownia")  # their five examples are picked by hand, the others held


def of(lines: list[str], tool: str) -> list[str]:
    return [line for line in lines if json.loads(line)["id"].startswith(f"{tool}-")]


def splits(train: list[str], test: list[str]) -> dict[Path, list[str]]:
    """Each file's lines, from the lines of tools-train.jsonl and of data/real/text.jsonl."""
    out: dict[Path, list[str]] = {}
    rng = random.Random(5)
    for tool in TRAINED:
        mine = of(train, tool)
        out[TEXT / f"{tool}-train.jsonl"] = mine
        out[TEXT / f"{tool}5-train.jsonl"] = rng.sample(mine, 5)
        out[REAL / f"{tool}-test.jsonl"] = of(test, tool)
    for tool, name in TESTS.items():
        out[REAL / f"{name}.jsonl"] = of(test, tool)
    ninja = of(test, "ninja")
    dev = [line for line in ninja if json.loads(line)["layout"] in NINJA_DEV]
    out[REAL / "ninja-dev.jsonl"] = dev
    out[REAL / "ninja-test.jsonl"] = [line for line in ninja if line not in dev]
    for tool in HELD:
        five = TEXT / f"{tool}5-train.jsonl"
        if five.exists():
            ids = {json.loads(line)["id"] for line in five.read_text("utf-8").splitlines()}
            ids |= {f"{tool}-{i}" for i in ids}  # label.py --train names a row by its file alone
            out[REAL / f"{tool}-held.jsonl"] = [
                line for line in of(test, tool) if json.loads(line)["id"] not in ids
            ]
    return out


def main() -> None:
    train = (TEXT / "tools-train.jsonl").read_text("utf-8").splitlines(keepends=True)
    test = (REAL / "text.jsonl").read_text("utf-8").splitlines(keepends=True)
    for path, lines in splits(train, test).items():
        path.write_text("".join(lines), "utf-8", newline="\n")
        print(f"{len(lines):4} -> {path}")


if __name__ == "__main__":
    main()
