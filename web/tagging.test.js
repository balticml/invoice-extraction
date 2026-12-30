import assert from "node:assert/strict";
import { test } from "node:test";

import { decode, features, TAGS, wordScores } from "./tagging.js";
import { splitWords } from "./words.js";

/** One-hot scores for a list of tags. */
const scores = (tags) =>
  tags.map((t) => {
    const row = new Float32Array(TAGS.length);
    row[TAGS.indexOf(t)] = 1;
    return row;
  });

test("B and I words become one span; a new B starts another", () => {
  const text = "Acme Ltd and Bolt";
  const spans = decode(text, splitWords(text), scores(["B-SELLER", "I-SELLER", "O", "B-SELLER"]));
  assert.deepEqual(
    spans.map((s) => text.slice(s.start, s.end)),
    ["Acme Ltd", "Bolt"],
  );
});

test("an I without its B starts a span, a label change splits", () => {
  const text = "x 12 street";
  const spans = decode(text, splitWords(text), scores(["O", "I-NET", "I-BUYER"]));
  assert.deepEqual(
    spans.map((s) => s.label),
    ["NET", "BUYER"],
  );
});

test("separators at the ends of a span are dropped, a final dot stays, punctuation alone goes", () => {
  const text = ", Mills Ltd. : - .";
  const tags = ["B-SELLER", "I-SELLER", "I-SELLER", "I-SELLER", "I-SELLER", "B-NUMBER", "I-NUMBER"];
  const spans = decode(text, splitWords(text), scores(tags));
  assert.deepEqual(
    spans.map((s) => text.slice(s.start, s.end)),
    ["Mills Ltd."],
  );
});

test("windows wrap the words in the special tokens and point at each word's first token", () => {
  const [w] = features([[5, 6], [7], [8, 9, 10]], 16, 2, 2, 1);
  assert.deepEqual(w.inputIds, [2, 5, 6, 7, 8, 9, 10, 1]);
  assert.deepEqual(w.wordTokens, [1, 3, 4]);
});

test("a word in two windows gets the mean of its scores", () => {
  const wins = [
    { firstWord: 0, inputIds: [], wordTokens: [1, 2] },
    { firstWord: 1, inputIds: [], wordTokens: [1] },
  ];
  const n = TAGS.length;
  const a = new Float32Array(3 * n);
  const b = new Float32Array(2 * n);
  a[2 * n] = 2; // word 1, tag O, window 0
  b[1 * n] = 4; // word 1, tag O, window 1
  const out = wordScores(wins, [a, b], 2, n);
  assert.equal(out[1][0], 3);
});

test("a value does not change field without whitespace (as test_tagging.py)", () => {
  const text = "INV-2026-057 07/11/2026 Total:726.00 due 2026-12-07.";
  const tags = ["B-NUMBER", "I-NUMBER", "I-NUMBER", "I-NUMBER", "B-ISSUE_DATE"];
  tags.push("B-ISSUE_DATE", "I-ISSUE_DATE", "I-ISSUE_DATE", "I-ISSUE_DATE", "I-ISSUE_DATE");
  tags.push("O", "O", "B-TOTAL", "I-TOTAL", "I-TOTAL", "O", "B-DUE_DATE", "O", "O", "O", "O", "O");
  const spans = decode(text, splitWords(text), scores(tags));
  assert.deepEqual(
    spans.map((s) => [text.slice(s.start, s.end), s.label]),
    [
      ["INV-2026-057", "NUMBER"],
      ["07/11/2026", "ISSUE_DATE"],
      ["726.00", "TOTAL"],
      ["2026-12-07", "DUE_DATE"],
    ],
  );
});
