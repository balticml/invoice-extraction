"""Spans to word labels and back: the BIO scheme the tagger is trained on, and its decoding.

A word inside a field value is `B-<LABEL>` where the value starts and `I-<LABEL>` after; every other
word is `O`. Only a word's first token carries the label, so a long name split into five
tokens counts once. `web/tagging.js` decodes the same way.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
import numpy.typing as npt

from invoice_extraction.fields import LABELS, Span
from invoice_extraction.words import Word, windows

TAGS = ("O", *(f"{p}-{label}" for label in LABELS for p in ("B", "I")))
TAG_ID = {t: i for i, t in enumerate(TAGS)}
# separators trimmed from the ends of a span; quotes stay, they belong to names („Zielone Wzgórze”)
EDGE = set(",;:()[]")
IGNORE = -100  # tokens that carry no label: specials and every token after a word's first

Floats = npt.NDArray[np.float32]


def word_tags(words: Sequence[Word], spans: Sequence[Span]) -> list[int]:
    """The tag id of every word. A word that a span only partly covers counts as inside it."""
    tags = [TAG_ID["O"]] * len(words)
    for span in spans:
        inside = [i for i, w in enumerate(words) if w.start < span.end and span.start < w.end]
        for k, i in enumerate(inside):
            tags[i] = TAG_ID[f"{'B' if k == 0 else 'I'}-{span.label}"]
    return tags


class Window(NamedTuple):
    """One model input: whole words `first_word` onwards, as many as fit."""

    first_word: int
    input_ids: list[int]
    word_tokens: list[int]  # position of each word's first token in input_ids, -1 if it has none
    labels: list[int]


def features(  # noqa: PLR0913 (the special ids are the tokenizer's, passed in to keep it out)
    ids: Sequence[Sequence[int]],
    tags: Sequence[int] | None,
    max_length: int,
    overlap: int,
    *,
    bos: int,
    eos: int,
) -> list[Window]:
    """The windows of one text, each `max_length` tokens at most with the two special tokens.

    A single word longer than a window is cut. Without `tags` every label is IGNORE.
    """
    out = []
    for a, b in windows([len(t) for t in ids], max_length - 2, overlap):
        input_ids, firsts, labels = [bos], [], [IGNORE]
        for i in range(a, b):
            piece = list(ids[i][: max(0, max_length - 1 - len(input_ids))])
            firsts.append(len(input_ids) if piece else -1)
            if piece:
                labels += [tags[i] if tags is not None else IGNORE] + [IGNORE] * (len(piece) - 1)
            input_ids += piece
        input_ids.append(eos)
        labels.append(IGNORE)
        out.append(Window(a, input_ids, firsts, labels))
    return out


def one_field_per_run(text: str, words: Sequence[Word], tags: list[str]) -> list[str]:
    """One field per run of characters without whitespace ("INV-2026-057", "2026-11-07").

    A value does not change field inside such a run: from the first tagged word of the run to its
    last letter or digit, every word continues that word's field. A label glued in front
    ("Total:726.00") stays out, and so does punctuation after the value ("2026-12-07.").
    """
    out = list(tags)
    i = 0
    while i < len(words):
        j = i + 1
        while j < len(words) and words[j].start == words[j - 1].end:
            j += 1
        first = next((k for k in range(i, j) if out[k] != "O"), None)
        if first is not None:
            label = out[first][2:]
            alnum = [k for k in range(first, j) if text[words[k].start : words[k].end].isalnum()]
            last = max([first, *alnum, *(k for k in range(first, j) if out[k] != "O")])
            for k in range(first + 1, last + 1):
                out[k] = f"I-{label}"
        i = j
    return out


def decode(text: str, words: Sequence[Word], scores: Floats) -> list[Span]:
    """Spans from per-word tag scores ([words, tags]); an I- without its B- starts a span.

    The tags first go through `one_field_per_run`. Separators at either end of a span (commas,
    semicolons, colons, brackets) are left out; quotes and a final "." stay ("„Zielone Wzgórze”",
    "Mills Ltd."); a span without a letter or digit is dropped.
    """
    runs: list[tuple[int, int, str]] = []  # first word, last word, label
    tags = one_field_per_run(text, words, [TAGS[t] for t in scores.argmax(-1).tolist()])
    for i, tag in enumerate(tags):
        if tag == "O":
            continue
        label = tag[2:]
        if tag.startswith("I-") and runs and runs[-1][2] == label and runs[-1][1] == i - 1:
            runs[-1] = (runs[-1][0], i, label)
        else:
            runs.append((i, i, label))
    spans = []
    for a, b, label in runs:
        kept = list(words[a : b + 1])
        while kept and text[kept[0].start : kept[0].end] in EDGE:
            kept.pop(0)
        while kept and text[kept[-1].start : kept[-1].end] in EDGE:
            kept.pop()
        if any(text[w.start : w.end].isalnum() for w in kept):
            spans.append(Span(kept[0].start, kept[-1].end, label))
    return spans


def confidences(words: Sequence[Word], scores: Floats, spans: Sequence[Span]) -> list[float]:
    """Per span, the mean over its words of the probability that the word is in that field.

    A word's probability of a field is its B- and I- tags together, softmax over its tag scores.
    """
    z = scores - scores.max(-1, keepdims=True)
    probs = np.exp(z) / np.exp(z).sum(-1, keepdims=True)
    out = []
    for s in spans:
        inside = [i for i, w in enumerate(words) if s.start <= w.start and w.end <= s.end]
        field = probs[inside][:, [TAG_ID[f"B-{s.label}"], TAG_ID[f"I-{s.label}"]]].sum(-1)
        out.append(round(float(field.mean()), 6) if inside else 0.0)
    return out
