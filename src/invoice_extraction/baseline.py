"""An open LLM asked for the invoice's fields, scored like the model.

    invoice-baseline --model qwen2.5:7b-instruct-q4_K_M

Runs locally through Ollama (no API, no cost) on the same text the model reads (pdf.js output),
for the LLM-written test invoices and a seeded sample of the generated ones. The LLM answers
with JSON, each value copied as written; values are compared after the same normalisation as the
model's. Writes `runs/<time>-baseline-<model>/eval/<set>.json` and `answers.jsonl`.
"""

from __future__ import annotations

import json
import random
import statistics
import time
from pathlib import Path
from typing import Any

import httpx

from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.evaluate import eval_sets
from invoice_extraction.fields import LABELS
from invoice_extraction.files import new_run_dir, write_json
from invoice_extraction.metrics import score

OLLAMA = "http://localhost:11434/api/chat"
PROMPT = (
    "Read the invoice below (text extracted from a PDF) and give its fields, each value copied "
    "exactly as it appears:\n"
    "SELLER and BUYER: the company names; SELLER_VAT and BUYER_VAT: their VAT numbers; "
    "NUMBER: the invoice number; ISSUE_DATE and DUE_DATE: the invoice date and the payment due "
    "date; NET, VAT and TOTAL: the invoice's net sum, VAT sum and total to pay, the number only "
    "without currency; IBAN: the seller's bank account.\n"
    'Answer with JSON only: {"SELLER": "...", ...}; leave out a field that is not there.\n\n'
    "Invoice:\n"
)


def ask(client: httpx.Client, model: str, text: str) -> tuple[dict[str, str], str, float]:
    t = time.perf_counter()
    response = client.post(
        OLLAMA,
        json={
            "model": model,
            "messages": [{"role": "user", "content": PROMPT + text}],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "seed": 0, "num_predict": 512, "num_ctx": 8192},
        },
    )
    response.raise_for_status()
    answer = response.json()["message"]["content"]
    ms = (time.perf_counter() - t) * 1000
    try:
        got = json.loads(answer)
    except json.JSONDecodeError:
        return {}, answer, ms
    values = (
        {k: str(v) for k, v in got.items() if k in LABELS and v} if isinstance(got, dict) else {}
    )
    return values, answer, ms


def run(model: str, test_per_language: int) -> Path:
    sets = eval_sets()
    rng = random.Random(0)
    by_lang: dict[str, list[Any]] = {}
    for row in sets["test"]:
        by_lang.setdefault(row["lang"], []).append(row)
    sets["test"] = [r for rows in by_lang.values() for r in rng.sample(rows, test_per_language)]
    run_dir = new_run_dir("runs", f"baseline-{model.split(':', maxsplit=1)[0]}")
    answers = []
    with httpx.Client(timeout=600) as client:
        ask(client, model, "warm-up")
        for name, rows in sets.items():
            got, ms = [], []
            for row in rows:
                values, answer, took = ask(client, model, row["text"])
                got.append(values)
                ms.append(took)
                answers.append({"set": name, "id": row["id"], "answer": answer, "ms": round(took)})
            s = score(rows, got)
            result = {model: s, "median_ms": round(statistics.median(ms))}
            write_json(run_dir / "eval" / f"{name}.json", result)
            print(
                f"{name}: fields {s['fields_right']:.3f} invoices {s['invoices_right']:.3f}, "
                f"{result['median_ms']} ms"
            )
    with (run_dir / "answers.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(a, ensure_ascii=False) + "\n" for a in answers)
    write_json(run_dir / "summary.json", {"model": model, "test_per_language": test_per_language})
    return run_dir


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("--model", default="qwen2.5:7b-instruct-q4_K_M")
    p.add_argument("--test-per-language", type=int, default=20)
    a = p.parse_args(argv)
    print(run(a.model, a.test_per_language))


if __name__ == "__main__":
    main()
