"""Export a run for transformers.js: pruned vocabulary, ONNX, weight-only int8, small tokenizer.

    invoice-export --run runs/<dir> --out artifacts/mmbert-small-invoice-extraction

The embedding rows of the tokens seen in the training and validation texts are kept, with those
of made-up names and addresses in every language, the first `--keep-first` ids and the special
tokens; ids are remapped inside the graph, so token ids never change. Writes the
transformers.js layout: `<out>/config.json`, tokenizer files, `<out>/onnx/model.onnx` and
`<out>/onnx/model_quantized.onnx`, and `<out>/export.json` with sizes, the agreement of each
ONNX file with PyTorch, the score with the full and the pruned tokenizer on the LLM-written
test invoices, and the CPU latency, plus `<out>/parity.json`: the spans the int8 model finds in
those invoices, which `scripts/js-parity.mjs` checks the widget against. CPU only.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
import torch
import yaml
from tokenizers import Tokenizer
from torch import nn
from transformers import (
    AutoModelForTokenClassification,
    AutoTokenizer,
    PreTrainedModel,
    PreTrainedTokenizerBase,
)

from invoice_extraction import data, rules, words
from invoice_extraction.cli import parser, prepare_console
from invoice_extraction.evaluate import eval_sets
from invoice_extraction.fields import Span
from invoice_extraction.files import JsonDict, read_json, write_json
from invoice_extraction.latency import median_ms
from invoice_extraction.metrics import first_values, score
from invoice_extraction.predict import Forward, tag_texts, tag_texts_scored
from invoice_extraction.quantize import quantize_weight_only_int8
from invoice_extraction.tokenizer_prune import kept_ids, prune

OPSET = 17
TOKENIZER_FILES = (
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
)


class ExportWrapper(nn.Module):
    """(input_ids, attention_mask) -> logits, with the ids remapped to the pruned vocabulary."""

    vocab_map: torch.Tensor

    def __init__(self, model: PreTrainedModel, vocab_map: torch.Tensor):
        super().__init__()
        self.model = model
        self.register_buffer("vocab_map", vocab_map)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        ids = self.vocab_map[input_ids]
        logits: torch.Tensor = self.model(input_ids=ids, attention_mask=attention_mask).logits
        return logits


class HfTokenizer:
    """A `tokenizers.Tokenizer` with the batch call `words.encode` expects."""

    def __init__(self, tok: Tokenizer):
        self.tok = tok

    def __call__(self, text: list[str], *, add_special_tokens: bool) -> dict[str, list[list[int]]]:
        encs = self.tok.encode_batch(text, add_special_tokens=add_special_tokens)
        return {"input_ids": [e.ids for e in encs]}


def used_ids(tokenizer: PreTrainedTokenizerBase, splits: list[Path]) -> set[int]:
    """Every id the word pieces of the texts the run trained and validated on produce."""
    ids: set[int] = set()
    for split in splits:
        for row in data.read_jsonl(split):
            ids.update(i for piece in words.encode(tokenizer, row["text"])[1] for i in piece)
    return ids


NAMES_PER_LANGUAGE = 4000  # made-up names and addresses per language kept in the vocabulary


def name_ids(tokenizer: PreTrainedTokenizerBase, n: int = NAMES_PER_LANGUAGE) -> set[int]:
    """The ids of n made-up people, companies, streets and cities in each language (Faker).

    Real invoices name companies, people and places the training texts never did; their pieces
    are kept so that the export reads them as the PyTorch model does, not as unknown.
    """
    from faker import Faker

    from invoice_extraction.invoice import FAKER_LOCALE

    ids: set[int] = set()
    for lang, locale in sorted(FAKER_LOCALE.items()):
        fake = Faker(locale)
        fake.seed_instance(sorted(FAKER_LOCALE).index(lang))
        for _ in range(n):
            line = " ".join(
                (fake.name(), fake.company(), fake.street_address(), fake.postcode(), fake.city())
            )
            ids.update(i for piece in words.encode(tokenizer, line)[1] for i in piece)
    return ids


def prune_vocabulary(
    model: PreTrainedModel, tokenizer: PreTrainedTokenizerBase, keep_first: int, splits: list[Path]
) -> torch.Tensor:
    """Keep the rows of `used_ids` and `name_ids`, the specials and the first `keep_first` ids.

    BPE adds tokens in order of frequency, so the first ids are the common pieces of every
    language the tokenizer saw: names the training texts never used still split into pieces
    the model knows. Returns the old -> new id map.
    """
    keep = used_ids(tokenizer, splits) | {i for i in tokenizer.all_special_ids if i is not None}
    keep |= name_ids(tokenizer)
    keep |= set(range(min(keep_first, model.config.vocab_size)))
    unk = tokenizer.unk_token_id
    kept = sorted(keep | {unk})
    new_of_old = {old: new for new, old in enumerate(kept)}
    vocab_map = torch.full((model.config.vocab_size,), new_of_old[unk], dtype=torch.long)
    for old, new in new_of_old.items():
        vocab_map[old] = new
    old_embeddings = model.get_input_embeddings()
    assert isinstance(old_embeddings, nn.Embedding)
    new_embeddings = nn.Embedding(len(kept), old_embeddings.embedding_dim)
    new_embeddings.weight.data = old_embeddings.weight.data[torch.tensor(kept)].clone()
    model.set_input_embeddings(new_embeddings)
    return vocab_map


def export_onnx(wrapper: ExportWrapper, tokenizer: PreTrainedTokenizerBase, path: Path) -> None:
    sample = tokenizer(
        ["Nordic Timber Supplies Ltd., invoice 2026/117", "Total due: 1 234,56 EUR"],
        padding=True,
        return_tensors="pt",
    )
    with torch.no_grad():
        torch.onnx.export(
            wrapper,
            (sample["input_ids"], sample["attention_mask"]),
            str(path),
            input_names=["input_ids", "attention_mask"],
            output_names=["logits"],
            dynamic_axes={
                "input_ids": {0: "batch", 1: "sequence"},
                "attention_mask": {0: "batch", 1: "sequence"},
                "logits": {0: "batch", 1: "sequence"},
            },
            opset_version=OPSET,
            dynamo=False,
            do_constant_folding=True,
        )
    onnx.checker.check_model(str(path))


def ort_forward(path: Path, threads: int = 4) -> Forward:
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

    def forward(ids: np.ndarray, mask: np.ndarray) -> np.ndarray:
        logits: np.ndarray = session.run(["logits"], {"input_ids": ids, "attention_mask": mask})[0]
        return logits

    return forward


def torch_forward(wrapper: ExportWrapper) -> Forward:
    @torch.no_grad()
    def forward(ids: np.ndarray, mask: np.ndarray) -> np.ndarray:
        logits: np.ndarray = wrapper(torch.from_numpy(ids), torch.from_numpy(mask)).numpy()
        return logits

    return forward


def field_score(rows: list[data.Row], spans: list[list[Span]]) -> dict[str, Any]:
    got = [first_values(r["text"], s) for r, s in zip(rows, spans, strict=True)]
    return score(rows, got)


def export(run_dir: Path, out_dir: Path, keep_first: int = 0, tokenizer_first: int = 0) -> JsonDict:
    model_dir = run_dir / "model"
    model = AutoModelForTokenClassification.from_pretrained(
        model_dir, attn_implementation="eager", reference_compile=False, torch_dtype=torch.float32
    ).eval()
    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    summary = read_json(run_dir / "summary.json")
    vocab_size = int(model.config.vocab_size)
    cfg = yaml.safe_load((run_dir / "config.yaml").read_text("utf-8"))
    names = sorted({*cfg["train_splits"], cfg["validation_split"], "validation"})
    splits = [Path(cfg["data_dir"]) / f"{name}.jsonl" for name in names]
    vocab_map = prune_vocabulary(model, tokenizer, keep_first, splits)
    wrapper = ExportWrapper(model, vocab_map).eval()
    stats: JsonDict = {
        "run": run_dir.name,
        "params": sum(p.numel() for p in model.parameters()),
        "vocab": [vocab_size, int(model.get_input_embeddings().num_embeddings)],
        "keep_first": keep_first,
    }

    onnx_dir = out_dir / "onnx"
    onnx_dir.mkdir(parents=True, exist_ok=True)
    for name in TOKENIZER_FILES:
        if (model_dir / name).exists():
            shutil.copy(model_dir / name, out_dir / name)
    cfg = read_json(out_dir / "config.json")
    cfg["vocab_size"] = vocab_size  # the tokenizer's ids; the graph maps them to the kept rows
    cfg["max_length"], cfg["overlap"] = summary["max_length"], summary["overlap"]
    write_json(out_dir / "config.json", cfg)

    files = {
        "model.onnx": onnx_dir / "model.onnx",
        "model_quantized.onnx": onnx_dir / "model_quantized.onnx",
    }
    export_onnx(wrapper, tokenizer, files["model.onnx"])
    stats["quantized"] = quantize_weight_only_int8(
        files["model.onnx"], files["model_quantized.onnx"]
    )
    stats["size_mb"] = {k: round(v.stat().st_size / 1e6, 1) for k, v in files.items()}

    rows = eval_sets()["llm"]
    texts = [r["text"] for r in rows]
    special = (tokenizer.bos_token_id, tokenizer.eos_token_id, tokenizer.pad_token_id)
    options = {
        "special": special,
        "max_length": summary["max_length"],
        "overlap": summary["overlap"],
    }
    reference = tag_texts(texts, tokenizer, torch_forward(wrapper), **options)
    stats["parity"] = {"n": len(texts), "torch": field_score(rows, reference)}
    for name, path in files.items():
        got = tag_texts(texts, tokenizer, ort_forward(path), **options)
        same = sum(a == b for a, b in zip(got, reference, strict=True))
        stats["parity"][name] = {"same_spans": same, "score": field_score(rows, got)}

    stats["tokenizer"] = prune_tokenizer(out_dir, tokenizer_first)
    pruned = HfTokenizer(Tokenizer.from_file(str(out_dir / "tokenizer.json")))
    scored = tag_texts_scored(texts, pruned, ort_forward(files["model_quantized.onnx"]), **options)
    got = [spans for spans, _ in scored]
    stats["tokenizer"]["score_pruned"] = field_score(rows, got)
    # "model + rules": VAT numbers and IBAN checked by the rules
    combined = [
        rules.combine(r["text"], first_values(r["text"], s)) for r, s in zip(rows, got, strict=True)
    ]
    stats["tokenizer"]["score_pruned_with_rules"] = score(rows, combined)
    # what the browser must reproduce: scripts/js-parity.mjs runs the widget's code on these
    parity = [
        {"text": t, "spans": [list(s) for s in g], "confidence": c}
        for t, (g, c) in zip(texts, scored, strict=True)
    ]
    write_json(out_dir / "parity.json", parity)

    forward = ort_forward(files["model_quantized.onnx"])
    stats["latency_ms_cpu_4_threads"] = (
        median_ms(lambda: [tag_texts([t], tokenizer, forward, **options) for t in texts[:20]]) / 20
    )
    write_json(out_dir / "export.json", stats)
    return stats


def tag_with_export(
    artifact: Path, texts: Sequence[str], batch_size: int = 32
) -> list[tuple[list[Span], list[float]]]:
    """Spans and confidences from an export as the browser runs it: int8, pruned tokenizer."""
    config = read_json(artifact / "config.json")
    tokenizer = HfTokenizer(Tokenizer.from_file(str(artifact / "tokenizer.json")))
    hf = AutoTokenizer.from_pretrained(artifact)  # the special ids; the pruned list keeps them
    return tag_texts_scored(
        texts,
        tokenizer,
        ort_forward(artifact / "onnx" / "model_quantized.onnx"),
        special=(hf.bos_token_id, hf.eos_token_id, hf.pad_token_id),
        max_length=config["max_length"],
        overlap=config["overlap"],
        batch_size=batch_size,
    )


def prune_tokenizer(out_dir: Path, first: int = 0) -> JsonDict:
    """Replace `tokenizer.json` by the pruned one; the original stays as `tokenizer.full.json`.

    The tokenizer also keeps the first `first` ids that the graph sends to UNK: a word made of
    them reaches the model as UNK, as with the full tokenizer, not split into other pieces
    (which read names worse on the development sets).
    """
    path, backup = out_dir / "tokenizer.json", out_dir / "tokenizer.full.json"
    shutil.copyfile(path, backup)
    full = json.loads(backup.read_text(encoding="utf-8"))
    vocab = full["model"]["vocab"]
    keep = kept_ids(out_dir / "onnx" / "model_quantized.onnx", len(vocab), vocab["<unk>"])
    pruned, stats = prune(full, keep | set(range(min(first, len(vocab)))))
    path.write_text(
        json.dumps(pruned, ensure_ascii=False, separators=(",", ":")), "utf-8", newline="\n"
    )
    stats["bytes"] = [backup.stat().st_size, path.stat().st_size]
    return stats


def main(argv: list[str] | None = None) -> None:
    prepare_console()
    p = parser(__doc__)
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--keep-first", type=int, default=32768, help="also keep the first n token ids")
    p.add_argument(
        "--tokenizer-first",
        type=int,
        default=160000,
        help="the tokenizer also keeps the first n ids (sent to UNK by the graph)",
    )
    a = p.parse_args(argv)
    stats = export(a.run, a.out, a.keep_first, a.tokenizer_first)
    print(
        json.dumps(
            {k: stats[k] for k in ("params", "vocab", "size_mb", "latency_ms_cpu_4_threads")}
        )
    )


if __name__ == "__main__":
    main()
