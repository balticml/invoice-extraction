from __future__ import annotations

import numpy as np

from invoice_extraction import words
from invoice_extraction.fields import Span
from invoice_extraction.tagging import IGNORE, TAG_ID, TAGS, Floats, decode, features, word_tags


def one_hot(tags: list[str]) -> Floats:
    out = np.zeros((len(tags), len(TAGS)), dtype=np.float32)
    for i, t in enumerate(tags):
        out[i, TAG_ID[t]] = 1
    return out


def test_tags_round_trip_through_decode() -> None:
    text = "Seller: Mills Ltd., total 1 230,00 GBP"
    spans = [Span(8, 18, "SELLER"), Span(26, 34, "TOTAL")]
    ws = words.split(text)
    tags = [TAGS[t] for t in word_tags(ws, spans)]
    assert decode(text, ws, one_hot(tags)) == spans  # the final "." of "Ltd." stays


def test_separators_at_the_ends_of_a_span_are_dropped() -> None:
    text = ": INV-7 ,"
    got = decode(text, words.split(text), one_hot(["I-NUMBER"] * len(words.split(text))))
    assert got == [Span(2, 7, "NUMBER")]
    text = ", . -"
    assert decode(text, words.split(text), one_hot(["B-NUMBER", "I-NUMBER", "I-NUMBER"])) == []


def test_a_word_partly_inside_a_span_counts_as_inside() -> None:
    ws = words.split("Kowalskiego")
    assert word_tags(ws, [Span(0, 8, "BUYER")]) == [TAG_ID["B-BUYER"]]


def test_only_a_words_first_token_carries_its_label() -> None:
    [w] = features([[10, 11, 12], [13]], [TAG_ID["B-SELLER"], TAG_ID["O"]], 16, 2, bos=1, eos=2)
    assert w.input_ids == [1, 10, 11, 12, 13, 2]
    assert w.word_tokens == [1, 4]
    assert w.labels == [IGNORE, TAG_ID["B-SELLER"], IGNORE, IGNORE, TAG_ID["O"], IGNORE]


def test_a_word_longer_than_a_window_is_cut() -> None:
    wins = features([list(range(10, 30))], None, 8, 2, bos=1, eos=2)
    assert len(wins[0].input_ids) == 8


def test_a_value_does_not_change_field_without_whitespace() -> None:
    text = "INV-2026-057 07/11/2026 Total:726.00 due 2026-12-07."
    tags = ["B-NUMBER", "I-NUMBER", "I-NUMBER", "I-NUMBER", "B-ISSUE_DATE"]
    tags += ["B-ISSUE_DATE", "I-ISSUE_DATE", "I-ISSUE_DATE", "I-ISSUE_DATE", "I-ISSUE_DATE"]
    tags += ["O", "O", "B-TOTAL", "I-TOTAL", "I-TOTAL", "O", "B-DUE_DATE", "O", "O", "O", "O", "O"]
    got = [(text[s.start : s.end], s.label) for s in decode(text, words.split(text), one_hot(tags))]
    assert got == [
        ("INV-2026-057", "NUMBER"),
        ("07/11/2026", "ISSUE_DATE"),
        ("726.00", "TOTAL"),
        ("2026-12-07", "DUE_DATE"),
    ]
