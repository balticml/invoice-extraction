/* Model windows and the BIO decoding, as in src/invoice_extraction/tagging.py and predict.py. */

import { LABELS } from "./fields.js";
import { windows } from "./words.js";

/** @typedef {import("./fields.js").Span} Span */
/** @typedef {import("./words.js").Word} Word */
/** @typedef {{ firstWord: number, inputIds: number[], wordTokens: number[] }} Window */

export const TAGS = ["O", ...LABELS.flatMap((l) => [`B-${l}`, `I-${l}`])];

/**
 * The windows of one text: whole words, at most `maxLength` tokens with the two special tokens;
 * a single word longer than that is cut. `wordTokens` is each word's first token, -1 if none.
 * @param {number[][]} ids token ids per word
 * @param {number} maxLength
 * @param {number} overlap
 * @param {number} bos
 * @param {number} eos
 * @returns {Window[]}
 */
export function features(ids, maxLength, overlap, bos, eos) {
  return windows(
    ids.map((t) => t.length),
    maxLength - 2,
    overlap,
  ).map(([a, b]) => {
    const inputIds = [bos];
    const wordTokens = [];
    for (let i = a; i < b; i++) {
      const piece = ids[i].slice(0, Math.max(0, maxLength - 1 - inputIds.length));
      wordTokens.push(piece.length ? inputIds.length : -1);
      inputIds.push(...piece);
    }
    inputIds.push(eos);
    return { firstWord: a, inputIds, wordTokens };
  });
}

/**
 * Each word's first-token logits, averaged over the windows it is in; [nWords][nTags].
 * @param {Window[]} wins
 * @param {Float32Array[]} logits per window, [seq * nTags] flat
 * @param {number} nWords
 * @param {number} nTags
 * @returns {Float32Array[]}
 */
export function wordScores(wins, logits, nWords, nTags) {
  const total = Array.from({ length: nWords }, () => new Float32Array(nTags));
  const seen = new Float32Array(nWords);
  wins.forEach((w, k) => {
    w.wordTokens.forEach((pos, i) => {
      if (pos < 0) return;
      const row = total[w.firstWord + i];
      for (let t = 0; t < nTags; t++) row[t] += logits[k][pos * nTags + t];
      seen[w.firstWord + i] += 1;
    });
  });
  total.forEach((row, i) => row.forEach((v, t) => (row[t] = v / Math.max(seen[i], 1))));
  return total;
}

const ALNUM_WORD = /^[\p{L}\p{N}]+$/u;

/**
 * @param {Float32Array} row
 * @returns {number} the index of the largest value, the first one on a tie
 */
function argmax(row) {
  let best = 0;
  for (let t = 1; t < row.length; t++) if (row[t] > row[best]) best = t;
  return best;
}

/** Separators trimmed from the ends of a span; a final "." ("Mills Ltd.") and quotes ("„Zielone
 * Wzgórze”") stay, they belong to names. */
const EDGE = new Set([...",;:()[]"]);

/**
 * Within a run of characters without whitespace ("INV-2026-057") a value does not change field:
 * from the first tagged word of the run to its last letter or digit, every word continues that
 * word's field (as tagging.py `one_field_per_run`).
 * @param {string} text
 * @param {Word[]} words
 * @param {string[]} tags
 * @returns {string[]}
 */
function oneFieldPerRun(text, words, tags) {
  const out = [...tags];
  let i = 0;
  while (i < words.length) {
    let j = i + 1;
    while (j < words.length && words[j].start === words[j - 1].end) j++;
    let first = -1;
    for (let k = i; k < j && first < 0; k++) if (out[k] !== "O") first = k;
    if (first >= 0) {
      const label = out[first].slice(2);
      let last = first;
      for (let k = first; k < j; k++) {
        if (out[k] !== "O" || ALNUM_WORD.test(text.slice(words[k].start, words[k].end))) last = k;
      }
      for (let k = first + 1; k <= last; k++) out[k] = `I-${label}`;
    }
    i = j;
  }
  return out;
}

/**
 * Spans from per-word tag scores, after `oneFieldPerRun`; an I- without its B- starts a span. Separators at either end
 * of a span are left out and a span without a letter or digit is dropped.
 * @param {string} text
 * @param {Word[]} words
 * @param {Float32Array[]} scores
 * @returns {Span[]}
 */
export function decode(text, words, scores) {
  /** @type {[number, number, string][]} first word, last word, label */
  const runs = [];
  const tags = oneFieldPerRun(
    text,
    words,
    scores.map((row) => TAGS[argmax(row)]),
  );
  tags.forEach((tag, i) => {
    if (tag === "O") return;
    const label = tag.slice(2);
    const last = runs.at(-1);
    if (tag.startsWith("I-") && last && last[2] === label && last[1] === i - 1) last[1] = i;
    else runs.push([i, i, label]);
  });
  return runs.flatMap(([a, b, label]) => {
    const kept = words.slice(a, b + 1);
    const at = (/** @type {Word} */ w) => text.slice(w.start, w.end);
    while (kept.length && EDGE.has(at(kept[0]))) kept.shift();
    while (kept.length && EDGE.has(at(/** @type {Word} */ (kept.at(-1))))) kept.pop();
    if (!kept.some((w) => ALNUM_WORD.test(at(w)))) return [];
    return [{ start: kept[0].start, end: /** @type {Word} */ (kept.at(-1)).end, label }];
  });
}

/**
 * Per span, the mean over its words of the probability that the word is in that field: its B- and
 * I- tags together, softmax over its tag scores (as tagging.py `confidences`).
 * @param {Word[]} words
 * @param {Float32Array[]} scores
 * @param {Span[]} spans
 * @returns {number[]}
 */
export function confidences(words, scores, spans) {
  return spans.map((s) => {
    const inside = words.flatMap((w, i) => (s.start <= w.start && w.end <= s.end ? [i] : []));
    if (!inside.length) return 0;
    const b = TAGS.indexOf(`B-${s.label}`);
    let total = 0;
    for (const i of inside) {
      const row = scores[i];
      const top = Math.max(...row);
      let sum = 0;
      for (const v of row) sum += Math.exp(v - top);
      total += (Math.exp(row[b] - top) + Math.exp(row[b + 1] - top)) / sum;
    }
    return Math.round((total / inside.length) * 1e6) / 1e6;
  });
}
