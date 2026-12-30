"""Read the test invoices with rules alone and with a trained model, and score both.

    invoice-eval --run runs/<dir>

Two sets: `test`, invoices from the generator with a seed of their own, and `llm`, the invoices a
local LLM wrote from scratch and that were checked by hand (`data/test/text.jsonl`), the number
that counts. Writes `<run>/eval/<set>.json` with the scores of both systems and
`<run>/eval/<set>-answers.jsonl` with what the model read, for reading the mistakes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from invoice_extraction import data, review, rules
from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.fields import Span
from invoice_extraction.files import read_json, write_json
from invoice_extraction.metrics import first_values, score
from invoice_extraction.predict import Forward

LLM_SET = Path("data/test/text.jsonl")


def eval_sets() -> dict[str, list[data.Row]]:
    return {"test": data.read_split("test"), "llm": data.read_split("text", LLM_SET.parent)}


def model_forward(run: Path) -> tuple[Any, Forward, dict[str, Any]]:
    """The run's tokenizer and a batched forward pass on the GPU when there is one."""
    import numpy as np
    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModelForTokenClassification.from_pretrained(run / "model").to(device).eval()
    tokenizer = AutoTokenizer.from_pretrained(run / "model")

    @torch.no_grad()
    def forward(ids: np.ndarray, mask: np.ndarray) -> np.ndarray:
        out = model(
            input_ids=torch.from_numpy(ids).to(device),
            attention_mask=torch.from_numpy(mask).to(device),
        )
        logits: np.ndarray = out.logits.float().cpu().numpy()
        return logits

    return tokenizer, forward, read_json(run / "summary.json")


THRESHOLDS = [round(0.3 + 0.05 * k, 2) for k in range(14)]  # 0.30 .. 0.95
WRONG_COST = 4  # a wrong value shown costs as much as four fields left "not sure"


def scored_texts(run: Path, texts: list[str]) -> list[tuple[list[Span], list[float]]]:
    from invoice_extraction.predict import tag_texts_scored

    tokenizer, forward, summary = model_forward(run)
    special = (tokenizer.bos_token_id, tokenizer.eos_token_id, tokenizer.pad_token_id)
    return tag_texts_scored(
        texts, tokenizer, forward, special=special,
        max_length=summary["max_length"], overlap=summary["overlap"], batch_size=16,
    )  # fmt: skip


def shown_values(
    rows: list[data.Row], scored: list[tuple[list[Span], list[float]]], t: float
) -> list[dict[str, str]]:
    return [
        review.shown(review.review(r["text"], spans, conf, t))
        for r, (spans, conf) in zip(rows, scored, strict=True)
    ]


def choose_threshold(
    rows: list[data.Row], scored: list[tuple[list[Span], list[float]]]
) -> dict[str, Any]:
    """The confidence threshold with the most fields right less WRONG_COST times the wrong ones.

    Chosen on held-out invoices of the training sources, never on a test set.
    """
    grid = {}
    for t in THRESHOLDS:
        s = score(rows, shown_values(rows, scored, t))
        grid[t] = {"right": s["fields_right"], "wrong": s["fields_wrong"]}
    best = max(THRESHOLDS, key=lambda t: grid[t]["right"] - WRONG_COST * grid[t]["wrong"])
    return {"threshold": best, "grid": grid}


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("--run", required=True, type=Path)
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="NAME=TEXT_JSONL",
        help="another labelled set to score, e.g. real=data/real/text.jsonl",
    )
    p.add_argument(
        "--private",
        action="append",
        default=[],
        metavar="NAME=TEXT_JSONL",
        help="a set scored in aggregate only: nothing it contains is written or printed",
    )
    p.add_argument(
        "--tune",
        action="append",
        default=[],
        type=Path,
        help="a development set of real layouts the threshold is also chosen on (never a test set)",
    )
    a = p.parse_args(argv)
    # the threshold is set on held-out training material (LLM-written and tool-exported invoices)
    # and on development sets of layouts the model never trained on
    validation = data.read_split("llm-validation") + data.read_split("tools-validation")
    for path in a.tune:
        validation += data.read_jsonl(path)
    chosen = choose_threshold(validation, scored_texts(a.run, [r["text"] for r in validation]))
    t = chosen["threshold"]
    write_json(a.run / "eval" / "threshold.json", {**chosen, "tuned_on": [str(x) for x in a.tune]})
    print(f"threshold {t} (chosen on llm-validation, tools-validation and {len(a.tune)} more)")
    sets = eval_sets()
    for name, path in (x.split("=", 1) for x in a.set):
        sets[name] = data.read_jsonl(Path(path))
    private = {
        name: data.read_jsonl(Path(path)) for name, path in (x.split("=", 1) for x in a.private)
    }
    for name, rows in [*sets.items(), *private.items()]:
        texts = [r["text"] for r in rows]
        scored = scored_texts(a.run, texts)
        model_values = [first_values(tx, sp) for tx, (sp, _) in zip(texts, scored, strict=True)]
        invoice = [review.is_invoice(tx)[0] for tx in texts]
        result = {
            "rules": score(rows, [rules.read(tx) for tx in texts]),
            "model": score(rows, model_values),
            "model+rules": score(
                rows, [rules.combine(tx, v) for tx, v in zip(texts, model_values, strict=True)]
            ),
            # what the widget shows: nothing for a document it takes for no invoice
            "shown": score(
                rows,
                [
                    v if ok else {}
                    for v, ok in zip(shown_values(rows, scored, t), invoice, strict=True)
                ],
            ),
            "taken_for_invoices": sum(invoice) / max(1, len(rows)),
            "threshold": t,
        }
        write_json(a.run / "eval" / f"{name}.json", result)
        if name not in private:
            with (a.run / "eval" / f"{name}-answers.jsonl").open(
                "w", encoding="utf-8", newline="\n"
            ) as f:
                for row, got in zip(rows, model_values, strict=True):
                    f.write(json.dumps({"id": row["id"], "model": got}, ensure_ascii=False) + "\n")
        for system in ("rules", "model", "model+rules", "shown"):
            s = result[system]
            print(
                f"{name:7} {system:11} fields {s['fields_right']:.3f} "
                f"wrong {s['fields_wrong']:.3f} invoices {s['invoices_right']:.3f} "
                f"clean {s['invoices_clean']:.3f}"
            )
        print(f"{name:7} taken for invoices {result['taken_for_invoices']:.3f}")


if __name__ == "__main__":
    main()
