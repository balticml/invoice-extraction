/* What the widget shows: an invoice or not, and each field's value or "not sure". The same code as
   src/invoice_extraction/review.py (tests/fields_cases.json keeps them equal). */

import {
  cents,
  compact,
  IBAN_LENGTH,
  ibanValid,
  identifiers,
  validPart,
  VAT,
  vatCheck,
  vatProven,
  vatValid,
} from "./fields.js";
import { REVIEW_WORDS, ROLE_WORDS } from "./locale_words.js";

/** @typedef {import("./fields.js").Span} Span */
/** @typedef {{ value: string | null, why: string, confidence: number }} Field */

const AMOUNTS = ["NET", "VAT", "TOTAL"];
const DATES = ["ISSUE_DATE", "DUE_DATE"];

// not inside a word, by Unicode letters, digits and "_" (Python's \w)
const W = "[\\p{L}\\p{N}_]";
const AMOUNT_ANY = /(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+|\d+)(?:[.,]\d{2})?(?!\d|[.,]\d)/gu;
const IBAN_LOOSE = /(?<![\p{L}\p{N}])(?:[A-Z]{2} ?)?\d{2}(?: ?[A-Z0-9]{2,4}){3,8}(?![\p{L}\p{N}])/gu;
const DATE = new RegExp(
  `(?<!${W})(\\d{4})[-./](\\d{2})[-./](\\d{2})(?!${W})|(?<!${W})(\\d{1,2})[-./](\\d{1,2})[-./](\\d{2,4})(?!${W})`,
  "gu",
);
const YEAR_NEAR_DAY = /\d{1,2}\D{1,20}(?:19|20)\d{2}(?!\d)|(?<!\d)(?:19|20)\d{2}\D{1,20}\d{1,2}/u;

const TOP_LINES = 12;
/** @param {string} w */
const escape = (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** Where the line holding `end` starts, less one: Python's text.rfind("\n", 0, end). */
const rfind = (/** @type {string} */ text, /** @type {number} */ end) =>
  end <= 0 ? -1 : text.lastIndexOf("\n", end - 1);
// a letter or a digit (Python's [^\W_])
const LN = "[\\p{L}\\p{N}]";
/**
 * Words as alternatives; a stem shorter than five letters only at the start of a word (as
 * review.py `_any`).
 * @param {string[]} words
 */
const any = (words) =>
  [...new Set(words)]
    .sort((a, b) => b.length - a.length || (a < b ? -1 : a > b ? 1 : 0))
    .map((w) => (w.length < 5 ? `(?<!${LN})` : "") + escape(w))
    .join("|");
// the words of the first six languages here, the others' from locale_words.js; "?" in the two
// classes: the letter of "faktūra" or "sąskaita" a PDF font failed to map
const INVOICE_WORDS = new RegExp(
  `fakt[uū?]r|invoice|rechnung|factur|s[ą?]skait|${any(REVIEW_WORDS.invoice_words)}`,
  "iu",
);
const NOT_INVOICE_WORDS = new RegExp(
  "pro[ -]?forma|rachunek|umow[ay] zlecenia|umow[ay] o dzieło|paragon|wezwanie do zapłaty|" +
    "potwierdzenie zamówienia|oferta|" +
    `receipt|quotation|(?<!${W})quote(?!${W})|delivery note|order confirmation|payslip|` +
    "statement of account|" +
    "quittung|kassenbon|angebot|kostenvoranschlag|lieferschein|auftragsbestätigung|mahnung|" +
    `(?<!${W})devis(?!${W})|bon de livraison|(?<!${W})reçu(?!${W})|ticket de caisse|` +
    "presupuesto|albarán|recibo|" +
    "kvitas|pasiūlymas|važtaraštis|" +
    any(REVIEW_WORDS.not_invoice_words),
  "iu",
);
const NEVER_INVOICE = new RegExp(
  `pro[ -]?forma|umow[ay] zlecenia|umow[ay] o dzieło|${any(REVIEW_WORDS.never_invoice)}`,
  "iu",
);
const VAT_WORDS = new RegExp(
  `(?<!${LN})(?:VAT|MwSt|USt|TVA|IVA|PVM|${[...new Set(REVIEW_WORDS.vat_words)].sort().map(escape).join("|")})(?!${LN})|\\d\\s?%`,
  "iu",
);

/**
 * Whether `text` reads as a VAT invoice; if not, why ("title", "no invoice word", "no VAT").
 * @param {string} text
 * @returns {[boolean, string]}
 */
export function isInvoice(text) {
  const top = text.split("\n").slice(0, TOP_LINES).join("\n");
  const yes = top.search(INVOICE_WORDS);
  const no = top.search(NOT_INVOICE_WORDS);
  // the document names itself first; a pro forma or a bill for a contract never is an invoice
  if (NEVER_INVOICE.test(top) || (no >= 0 && (yes < 0 || no < yes))) return [false, "title"];
  if (!INVOICE_WORDS.test(text)) return [false, "no invoice word"];
  if (!VAT_WORDS.test(text)) return [false, "no VAT"];
  return [true, ""];
}

/**
 * Check digits of an IBAN, also of one written without its country code ("61 1090 ...").
 * @param {string} value
 */
function ibanOk(value) {
  const v = compact(value);
  if (ibanValid(v)) return true;
  if (!/^\d{2}[A-Z0-9]+$/.test(v)) return false;
  return Object.entries(IBAN_LENGTH).some(([c, n]) => n === v.length + 2 && ibanValid(c + v));
}

/**
 * @param {RegExp} pattern a /g regex
 * @param {string} text
 * @param {number} a
 * @param {number} b
 * @returns {[number, number][]}
 */
function overlapping(pattern, text, a, b) {
  return [...text.matchAll(pattern)]
    .map((m) => /** @type {[number, number]} */ ([m.index ?? 0, (m.index ?? 0) + m[0].length]))
    .filter(([ma, mb]) => ma < b && a < mb);
}

/**
 * @param {RegExp} pattern
 * @param {string} text
 * @param {Span} s
 * @param {(v: string) => boolean} valid
 * @returns {[number, number] | null}
 */
function validWithin(pattern, text, s, valid) {
  for (const [ma, mb] of overlapping(pattern, text, s.start, s.end)) {
    const part = validPart(text.slice(ma, mb), valid);
    if (part) {
      const a = ma + text.slice(ma, mb).indexOf(part);
      return [a, a + part.length];
    }
  }
  return null;
}

/**
 * Each span grown to the whole value it is a piece of (as review.py `repair`).
 * @param {string} text
 * @param {Span[]} spans
 * @returns {Span[]}
 */
export function repair(text, spans) {
  return spans.map((s) => {
    let [a, b] = [s.start, s.end];
    if (AMOUNTS.includes(s.label)) {
      for (const [ma, mb] of overlapping(AMOUNT_ANY, text, a, b)) [a, b] = [Math.min(a, ma), Math.max(b, mb)];
    } else if (DATES.includes(s.label)) {
      // the date the span is in; else one just before it ("12.03.2026 r" from "r")
      const inside = overlapping(DATE, text, a, b);
      const dates = inside.length ? inside : overlapping(DATE, text, Math.max(0, a - 3), b);
      if (dates.length) [a, b] = dates[0];
    } else if (s.label === "IBAN") {
      [a, b] = validWithin(IBAN_LOOSE, text, s, ibanOk) ?? [a, b];
    } else if (s.label === "SELLER_VAT" || s.label === "BUYER_VAT") {
      [a, b] = validWithin(VAT, text, s, vatValid) ?? [a, b];
    }
    return { start: a, end: b, label: s.label };
  });
}

/** @type {(a: Span, b: Span) => number} reading order, as Python sorts spans */
const byPlace = (a, b) => a.start - b.start || a.end - b.end || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0);

/**
 * The spans in reading order, each with its confidence.
 * @param {Span[]} spans
 * @param {number[]} confidence
 * @returns {[Span, number][]}
 */
const inOrder = (spans, confidence) =>
  spans.map((s, i) => /** @type {[Span, number]} */ ([s, confidence[i]])).sort(([a], [b]) => byPlace(a, b));

/**
 * The first value of each field in reading order, with the lowest confidence of its pieces.
 * @param {string} text
 * @param {Span[]} spans
 * @param {number[]} confidence
 * @returns {Record<string, [string, number]>}
 */
function firstScored(text, spans, confidence) {
  /** @type {Record<string, [string, number]>} */
  const out = {};
  /** @type {Record<string, number>} */
  const last = {};
  for (const [s, c] of inOrder(spans, confidence)) {
    if (!(s.label in out)) {
      out[s.label] = [text.slice(s.start, s.end), c];
      last[s.label] = s.end;
    } else if (last[s.label] <= s.start && !text.slice(last[s.label], s.start).trim()) {
      const [v, c0] = out[s.label];
      out[s.label] = [`${v} ${text.slice(s.start, s.end)}`, Math.min(c0, c)];
      last[s.label] = s.end;
    }
  }
  return out;
}

const DATE_ANYWHERE = new RegExp(DATE.source, "u"); // .test on a /g regex would move its lastIndex

/**
 * A numeric date, or a day and a year with a month between them ("7 listopada 2026").
 * @param {string} value
 */
function isDate(value) {
  return DATE_ANYWHERE.test(value) || YEAR_NEAR_DAY.test(value);
}

/** @param {string} s */
const bare = (s) => s.replace(/[^\p{L}\p{N}_]+/gu, "").toLowerCase();
/** @param {string} s letters and digits only (review.py `_bare`) */
const bareLN = (s) => s.replace(/[^\p{L}\p{N}]+/gu, "").toLowerCase();

/** @typedef {[string, number, number, string, number]} Run label, start, end, value, confidence */

/**
 * Every value the model marked, in reading order, with the lowest confidence of its pieces (as
 * review.py `runs`).
 * @param {string} text
 * @param {Span[]} spans
 * @param {number[]} confidence
 * @returns {Run[]}
 */
function runs(text, spans, confidence) {
  /** @type {Run[]} */
  const out = [];
  /** @type {Record<string, number>} */
  const last = {};
  for (const [s, c] of inOrder(spans, confidence)) {
    const i = last[s.label];
    if (i !== undefined && out[i][2] <= s.start && !text.slice(out[i][2], s.start).trim()) {
      const [label, a, , v, c0] = out[i];
      out[i] = [label, a, s.end, `${v} ${text.slice(s.start, s.end)}`, Math.min(c0, c)];
    } else {
      last[s.label] = out.length;
      out.push([s.label, s.start, s.end, text.slice(s.start, s.end), c]);
    }
  }
  return out;
}

// the words that head a seller or a buyer, in every language (as review.py)
/** @type {Record<string, string>} */
const ROLE_OF = {};
for (const [role, words] of Object.entries(ROLE_WORDS)) for (const w of words) ROLE_OF[w] = role;
const ROLE_WORD = new RegExp(
  `(?<!${LN})(?:${Object.keys(ROLE_OF)
    .sort((a, b) => b.length - a.length || (a < b ? -1 : a > b ? 1 : 0))
    .map(escape)
    .join("|")})(?!${LN})`,
  "giu",
);
const HEADING_REACH = 300;

/**
 * Where `value` is printed, any whitespace between its words.
 * @param {string} text
 * @param {string} value
 */
function places(text, value) {
  const pattern = value.split(/\s+/).filter(Boolean).map(escape).join("\\s+");
  return pattern ? [...text.matchAll(new RegExp(pattern, "gu"))].map((m) => m.index ?? 0) : [];
}

const LEADING_WORDS = /^\p{L}+(?: \p{L}+)?$/u; // one or two words of letters
const ROLE_WORD_ONE = new RegExp(ROLE_WORD.source, "iu");

/**
 * A name with the one or two words before it on its line, after any "Name:": letters only and no
 * heading, title or label; null when there are none.
 * @param {string} text
 * @param {string} value
 * @returns {string | null}
 */
function grownBack(text, value) {
  const at = places(text, value);
  if (!at.length) return null;
  const start = rfind(text, at[0]) + 1;
  const line = text.slice(start, at[0]);
  if (!line.includes(":")) return null; // only after a label ("Name: Kunden AG Mitte")
  const head = line.slice(line.lastIndexOf(":") + 1);
  const words = head.trim();
  if (!words || !head.endsWith(" ") || !LEADING_WORDS.test(words)) return null;
  if (ROLE_WORD_ONE.test(words) || INVOICE_WORDS.test(words) || VAT_WORDS.test(words)) return null;
  return `${words} ${value}`;
}

/** @param {string} line the role a line is the heading of: it is only that word */
const roleLabel = (line) =>
  ROLE_OF[
    line
      .trim()
      .replace(/\s*[:,;.]\s*$/u, "")
      .toLowerCase()
  ] ?? null;

/**
 * The role a line starts with, the rest of it another column's ("Bill to, Invoice no. 7"). Not
 * when the rest holds one of the two names ("Buyer: Alpha Ltd" heads Alpha, not the line below
 * it) or another role (a row of headings, `headingOrder`).
 * @param {string} line
 * @param {string[]} names
 * @returns {string | null}
 */
function labelStart(line, names) {
  line = line.trim();
  const found = [...line.matchAll(ROLE_WORD)];
  if (found.length !== 1 || found[0].index !== 0) return null;
  const rest = line.slice(found[0][0].length);
  if (!/^\s*[:,]?\s+\S/u.test(rest)) return null;
  const restBare = bareLN(rest);
  if (names.some((n) => bareLN(n) && restBare.includes(bareLN(n)))) return null;
  return ROLE_OF[found[0][0].toLowerCase()];
}

/**
 * The amount of `x` cents as the page prints it, if it does.
 * @param {string} text
 * @param {number} x
 * @returns {string | null}
 */
function printed(text, x) {
  for (const m of text.matchAll(AMOUNT_ANY)) if (cents(m[0]) === x) return m[0];
  return null;
}

const CENTS = /[.,]\d{2}$/u;

/**
 * The net or the total alone: the other two, when one pair on the page adds up with it. Only
 * amounts printed with cents count, and only when no second pair fits.
 * @param {string} text
 * @param {Record<string, Field>} out
 * @param {string} label
 * @param {number} x cents
 */
function fromOneAmount(text, out, label, x) {
  /** @type {Map<number, string>} each amount printed with cents, as first written */
  const all = new Map();
  for (const m of text.matchAll(AMOUNT_ANY)) {
    const a = CENTS.test(m[0]) ? cents(m[0]) : null;
    if (a !== null && a > 0 && !all.has(a)) all.set(a, m[0]);
  }
  if (!all.has(x)) return;
  /** @type {[number, number, number][]} */
  const pairs = [];
  for (const y of all.keys()) {
    if (label === "NET" && y > x && all.has(y - x) && y - x < x) pairs.push([x, y - x, y]);
    if (label === "TOTAL" && y < x && all.has(x - y) && x - y < y) pairs.push([y, x - y, x]);
  }
  if (pairs.length !== 1) return;
  AMOUNTS.forEach((k, i) => {
    if (k !== label) out[k] = { value: all.get(pairs[0][i]) ?? null, why: "", confidence: out[label].confidence };
  });
}

/**
 * Two of net, VAT and total shown: the third found on the page, or the two not shown. An invoice
 * prints all three, so the missing one is on the page if the two are right. With a total, a net
 * and VAT that add up to it are looked for among the page's amounts (a line's amount read as the
 * net); a net equal to the total needs no VAT.
 * @param {string} text
 * @param {Record<string, Field>} out
 */
function completeAmounts(text, out) {
  /** @type {Record<string, number | null>} */
  const have = {};
  for (const k of AMOUNTS) if (out[k] && out[k].why === "" && out[k].value !== null) have[k] = cents(out[k].value);
  const keys = Object.keys(have);
  if (keys.length === 1 && have[keys[0]] !== null) {
    fromOneAmount(text, out, keys[0], /** @type {number} */ (have[keys[0]]));
    return;
  }
  if (keys.length !== 2 || keys.some((k) => have[k] === null)) return;
  const confidence = Math.min(...keys.map((k) => out[k].confidence));
  const { NET: net, VAT: vat, TOTAL: total } = have;
  const missing = /** @type {string} */ (AMOUNTS.find((k) => !(k in have)));
  const want = { NET: (total ?? 0) - (vat ?? 0), VAT: (total ?? 0) - (net ?? 0), TOTAL: (net ?? 0) + (vat ?? 0) }[
    missing
  ];
  const written = want !== undefined && want > 0 ? printed(text, want) : null;
  const markBoth = () => keys.forEach((k) => (out[k] = { ...out[k], why: "sums" }));
  if (written) out[missing] = { value: written, why: "", confidence };
  else if (missing === "VAT" && net === total) return;
  else if (total !== undefined && total !== null) {
    // a net and VAT on the page that add up to this total
    const all = new Set();
    for (const m of text.matchAll(AMOUNT_ANY)) {
      const a = cents(m[0]);
      if (a !== null && a > 0 && a < total) all.add(a);
    }
    const n = [...all].sort((a, b) => b - a).find((a) => all.has(total - a) && total - a < a);
    if (n === undefined) markBoth();
    else {
      out.NET = { value: printed(text, n), why: "", confidence };
      out.VAT = { value: printed(text, total - n), why: "", confidence };
    }
  } else markBoth();
}

/**
 * The role named just before `at`: on its line, or by the line above.
 * @param {string} text
 * @param {number} at
 * @param {string[]} names
 */
function labelBefore(text, at, names) {
  const start = rfind(text, at) + 1;
  if (text.slice(start, at).trim()) return roleLabel(text.slice(start, at));
  if (start <= 0) return null;
  const above = rfind(text, Math.max(0, start - 1)) + 1;
  const line = text.slice(above, Math.max(above, start - 1));
  return roleLabel(line) ?? labelStart(line, names);
}

/**
 * The roles in a row of headings ("To  From  Details"), in order; null for any other line.
 * @param {string} line
 */
function headingOrder(line) {
  const found = [...line.matchAll(ROLE_WORD)].map((m) => ROLE_OF[m[0].toLowerCase()]);
  const others = line.replace(ROLE_WORD, " ").match(/[\p{L}\p{M}]+/gu) ?? [];
  return found.includes("seller") && found.includes("buyer") && others.length <= 1 ? [...new Set(found)] : null;
}

/**
 * What the page says of the model's seller and buyer: "swap", "doubt", "agree" or null (as
 * review.py `roles_check`).
 * @param {string} text
 * @param {string} seller
 * @param {string} buyer
 */
function rolesCheck(text, seller, buyer) {
  const sAt = places(text, seller);
  const bAt = places(text, buyer);
  if (!sAt.length || !bAt.length) return null;
  const byS = new Set(sAt.map((p) => labelBefore(text, p, [seller, buyer])).filter((x) => x !== null));
  const byB = new Set(bAt.map((p) => labelBefore(text, p, [seller, buyer])).filter((x) => x !== null));
  const only = (/** @type {Set<string>} */ s, /** @type {string} */ r) => s.size === 1 && s.has(r);
  if (only(byS, "buyer") && only(byB, "seller")) return "swap";
  if (only(byS, "buyer") || only(byB, "seller")) return "doubt";
  if (byS.has("seller") || byB.has("buyer")) return "agree";
  let at = 0;
  for (const line of text.split("\n")) {
    at += line.length + 1;
    const order = headingOrder(line);
    const s = sAt.find((p) => p >= at);
    const b = bAt.find((p) => p >= at);
    if (order && s !== undefined && b !== undefined && Math.min(s, b) - at <= HEADING_REACH)
      return order[0] !== (s < b ? "seller" : "buyer") ? "swap" : "agree";
  }
  return null;
}

const OWNER_REACH = 400;

/**
 * The party whose name is printed nearest before `value`, within OWNER_REACH characters (as
 * review.py `_owner`).
 * @param {string} text
 * @param {string} value
 * @param {[string, string][]} names
 */
function owner(text, value, names) {
  const at = text.indexOf(value);
  /** @type {string | null} */
  let best = null;
  let where = -1;
  for (const [label, name] of names) {
    for (const start of at > 0 ? places(text.slice(0, at), name) : []) {
      if (start > where && at - start <= OWNER_REACH) [best, where] = [label, start];
    }
  }
  return best;
}

const CUE_LETTERS = 5; // a role word this long says whose a number on its line is
const FOOT_LINES = 3; // the last lines of a page: the seller's footer
const PREFIXED = /(?<![\p{L}\p{N}])[A-Z]{2}\s?\d[\d \-]{5,12}[\dA-Z](?:B\d{2})?(?![\p{L}\p{N}])/gu;

/**
 * The party a VAT number is printed as belonging to, and whether the page says so itself: by a
 * role word before the number on its line ("USt-IdNr. Kunde:"), or by printing it in the footer
 * (`foot`), where the seller's stands; else it is the company named nearest above it, which
 * side-by-side blocks read line by line can get wrong.
 * @param {string} text
 * @param {string} value
 * @param {[string, string][]} names
 * @param {boolean} foot
 * @returns {[string | null, boolean]}
 */
function whose(text, value, names, foot) {
  const at = Math.max(text.indexOf(value), 0);
  // (a short word like "de" or "to" is a role only as a heading, not inside a line)
  const line = text.slice(rfind(text, at) + 1, at);
  const roles = [...line.matchAll(ROLE_WORD)].map((m) => m[0]).filter((w) => w.length >= CUE_LETTERS);
  if (roles.length) return [ROLE_OF[roles[roles.length - 1].toLowerCase()].toUpperCase(), true];
  if (foot) return ["SELLER", true];
  return [owner(text, value, names), false];
}

/**
 * Whether another VAT number is printed with no company name between it and `value`.
 * @param {string} text
 * @param {string} value
 * @param {[string, string][]} names
 */
function otherVatBeside(text, value, names) {
  const at = text.indexOf(value);
  for (const m of text.matchAll(PREFIXED)) {
    const other = m[0];
    if (at < 0 || compact(other) === compact(value) || compact(other).length > 14) continue; // (an IBAN)
    if (vatCheck(other) === false) continue;
    const [a, b] = [at, m.index ?? 0].sort((x, y) => x - y);
    if (!names.some(([, n]) => places(text.slice(a, b), n).length)) return true;
  }
  return false;
}

/**
 * Each VAT number given to the party the page prints it for, in place. Both read: they change
 * places when the page gives each to the other party, or says so of one and not the contrary of
 * the other. One read, another printed beside it with no company name between them: whose it is
 * cannot be told, and it is not shown.
 * @param {string} text
 * @param {Record<string, Field>} out
 */
function vatOwners(text, out) {
  const shown = (/** @type {string} */ label) => (out[label] && out[label].why === "" ? out[label].value : null);
  const [seller, buyer] = [shown("SELLER"), shown("BUYER")];
  if (!seller || !buyer) return;
  /** @type {[string, string][]} */
  const names = [
    ["SELLER", seller],
    ["BUYER", buyer],
  ];
  /** @type {[string, string][]} */
  const vats = [];
  for (const k of ["SELLER_VAT", "BUYER_VAT"]) {
    const v = shown(k);
    if (v !== null) vats.push([k, v]);
  }
  // the footer: the last lines, below the totals, no company named between the totals and it
  const total = shown("TOTAL");
  const below = total ? text.lastIndexOf(total) : -1;
  const lines = (/** @type {number} */ from) => text.slice(from).split("\n").length - 1;
  const foot = vats.map(([, v]) => {
    const at = text.indexOf(v);
    return (
      below >= 0 &&
      below < at &&
      lines(at) < FOOT_LINES &&
      !names.some(([, n]) => places(text.slice(below, at), n).length)
    );
  });
  const oneFoot = foot.filter(Boolean).length === 1; // both there: a list of numbers, not a footer
  const said = vats.map(([, v], i) => whose(text, v, names, oneFoot && foot[i]));
  const crossed = vats.map(([k], i) => said[i][0] !== null && `${said[i][0]}_VAT` !== k);
  const stays = said.some(([, page], i) => page && !crossed[i]);
  const crosses = said.some(([, page], i) => page && crossed[i]);
  if (vats.length === 2 && !stays && (crossed.every(Boolean) || crosses))
    [out.SELLER_VAT, out.BUYER_VAT] = [out.BUYER_VAT, out.SELLER_VAT];
  else if (vats.length === 1 && !said[0][1] && otherVatBeside(text, vats[0][1], names))
    out[vats[0][0]] = { ...out[vats[0][0]], why: "unsure" };
}

/**
 * Net, VAT and total that add up, the surest, among the amounts the model marked (as review.py
 * `best_triple`).
 * @param {string} text
 * @param {Span[]} spans
 * @param {number[]} confidence
 * @param {number} threshold
 * @returns {[string, number][] | null}
 */
function bestTriple(text, spans, confidence, threshold) {
  /** @type {Record<string, [string, number, number][]>} */
  const marked = { NET: [], VAT: [], TOTAL: [] };
  for (const [s, c] of inOrder(spans, confidence)) {
    const value = text.slice(s.start, s.end);
    const x = cents(value);
    if (s.label in marked && c >= threshold && x !== null) marked[s.label].push([value, c, x]);
  }
  /** @type {[string, number][] | null} */
  let best = null;
  let score = -1;
  for (const n of marked.NET)
    for (const v of marked.VAT)
      for (const t of marked.TOTAL)
        if (n[2] + v[2] === t[2] && n[2] > 0 && n[1] + v[1] + t[1] > score) {
          best = [
            [n[0], n[1]],
            [v[0], v[1]],
            [t[0], t[1]],
          ];
          score = n[1] + v[1] + t[1];
        }
  return best;
}

/**
 * The fields as the widget shows them (as review.py `review`).
 * @param {string} text
 * @param {Span[]} spans
 * @param {number[]} confidence one number (0..1) per span
 * @param {number} threshold
 * @returns {Record<string, Field>}
 */
export function review(text, spans, confidence, threshold) {
  const fixed = repair(text, spans);
  /** @type {Record<string, Field>} */
  const out = {};
  for (const [label, [value, conf]] of Object.entries(firstScored(text, fixed, confidence))) {
    out[label] = { value, why: conf >= threshold ? "" : "unsure", confidence: conf };
  }
  const shown = (/** @type {string} */ label) => (out[label] && out[label].why === "" ? out[label].value : null);
  const mark = (/** @type {string} */ label, /** @type {string} */ why) => (out[label] = { ...out[label], why });
  const allRuns = runs(text, fixed, confidence);
  for (const label of ["SELLER", "BUYER"]) {
    // a name cut at a line, printed whole further down
    const v = shown(label);
    if (v === null) continue;
    const longer = allRuns.filter(
      (r) =>
        r[0] === label &&
        r[4] >= threshold &&
        bareLN(r[3]).startsWith(bareLN(v)) &&
        bareLN(r[3]).length > bareLN(v).length,
    );
    if (longer.length) {
      const pick = longer.reduce((a, b) => (bareLN(b[3]).length > bareLN(a[3]).length ? b : a));
      out[label] = { value: pick[3], why: "", confidence: out[label].confidence };
    }
  }
  for (const label of ["SELLER", "BUYER"]) {
    // a name read without its first words on its line
    const v = shown(label);
    const grown = v ? grownBack(text, v) : null;
    if (grown) out[label] = { value: grown, why: "", confidence: out[label].confidence };
  }
  for (const label of ["SELLER", "BUYER"]) {
    // a name printed twice side by side (a logo, a heading)
    // ("Metz AG Metz AG", "Babak and Babak and Sons": from the second start on)
    const words = (shown(label) ?? "").split(/\s+/).filter(Boolean);
    const low = words.map((w) => w.toLowerCase());
    let cut = 0;
    for (let i = 1; i < words.length && !cut; i++)
      if (2 * i <= words.length && low.slice(i, 2 * i).join(" ") === low.slice(0, i).join(" ")) cut = i;
    if (cut) out[label] = { value: words.slice(cut).join(" "), why: "", confidence: out[label].confidence };
  }
  // the seller and the buyer as the page's headings name them
  const s0 = shown("SELLER");
  const b0 = shown("BUYER");
  const verdict = s0 && b0 ? rolesCheck(text, s0, b0) : null;
  if (verdict === "swap") [out.SELLER, out.BUYER] = [out.BUYER, out.SELLER];
  const found = identifiers(text);
  // (a VAT number of a shape no country has is left to the model's confidence)
  for (const [label, check] of /** @type {[string, (v: string) => boolean | null][]} */ ([
    ["SELLER_VAT", vatCheck],
    ["BUYER_VAT", vatCheck],
    ["IBAN", ibanOk],
  ])) {
    const v = shown(label);
    // (an IBAN read without its country code gives way to one printed whole)
    const bareIban = label === "IBAN" && v !== null && !ibanValid(compact(v));
    if ((v === null || check(v) !== true || bareIban) && found[label])
      out[label] = { value: found[label], why: "", confidence: 1 };
    else if (v !== null && check(v) === false) mark(label, "check digits");
  }
  vatOwners(text, out);
  // the page names one of the two otherwise, or names neither: who is who is not known, and the
  // model's first block as the seller is a guess (marked last, so that no number found by the
  // rules takes a place left empty)
  if (verdict === "doubt" || verdict === null)
    for (const label of ["SELLER", "BUYER", "SELLER_VAT", "BUYER_VAT"]) if (shown(label) !== null) mark(label, "role");
  for (const label of DATES) {
    const v = shown(label);
    if (v !== null && !isDate(v)) mark(label, "not a date");
  }
  // an invoice number read off a date: it is the issue or due date ("4/10/2026" alone is a common
  // number), or it has no digit at all
  const number = shown("NUMBER");
  const dates = DATES.filter((l) => out[l]?.value).map((l) => compact(out[l].value ?? ""));
  if (number !== null && (dates.includes(compact(number)) || !/\d/.test(number))) mark("NUMBER", "a date");
  for (const label of AMOUNTS) {
    const v = shown(label);
    if (v !== null && cents(v) === null) mark(label, "unsure");
  }
  let sums = AMOUNTS.map(shown);
  const addsUp = () => {
    const c = sums.map((s) => (s ? cents(s) : null));
    return c.every((x) => x !== null) && /** @type {number} */ (c[0]) + /** @type {number} */ (c[1]) === c[2];
  };
  if (!addsUp()) {
    // the first of each does not add up: three others the model marked may
    const best = bestTriple(text, fixed, confidence, threshold);
    if (best) {
      AMOUNTS.forEach((label, i) => (out[label] = { value: best[i][0], why: "", confidence: best[i][1] }));
      sums = AMOUNTS.map(shown);
    }
  }
  // (every amount shown here is a number)
  if (sums.every((s) => s) && !addsUp()) for (const l of AMOUNTS) mark(l, "sums");
  completeAmounts(text, out);
  for (const [a, b, same] of /** @type {[string, string, (x: string, y: string) => boolean][]} */ ([
    ["SELLER", "BUYER", (x, y) => bare(x) === bare(y)],
    ["SELLER_VAT", "BUYER_VAT", (x, y) => compact(x) === compact(y)],
  ])) {
    const va = shown(a);
    const vb = shown(b);
    if (va !== null && vb !== null && same(va, vb)) mark(out[a].confidence < out[b].confidence ? a : b, "same");
  }
  /** @type {Record<string, Field>} */
  const result = {};
  for (const [k, f] of Object.entries(out))
    result[k] = f.why === "" || f.why === "role" ? f : { value: null, why: f.why, confidence: f.confidence };
  return result;
}

/**
 * The values the widget shows.
 * @param {Record<string, Field>} fields
 * @returns {Record<string, string>}
 */
export function shownValues(fields) {
  /** @type {Record<string, string>} */
  const out = {};
  for (const [k, f] of Object.entries(fields)) if (f.value !== null && f.why === "") out[k] = f.value;
  return out;
}

/**
 * Whether check digits proved a VAT number or an IBAN, which earns the check mark: an IBAN whose
 * mod 97 holds, also without its country code; a VAT number a country's check-digit algorithm
 * verified. A number `review` shows because it has a shape no check digit guards is not proven
 * (as review.py `proven`).
 * @param {string} label
 * @param {string} value
 */
export const proven = (label, value) => (label === "IBAN" ? ibanOk(value) : vatProven(value));

/**
 * The check marks beside the values shown, null where a field is missing: per identifier whether
 * it is `proven`; `sums`: whether net + VAT = total (as review.py `checks`).
 * @param {Record<string, string>} values
 * @returns {{ SELLER_VAT: boolean | null, BUYER_VAT: boolean | null, IBAN: boolean | null, sums: boolean | null }}
 */
export function checks(values) {
  const [net, vat, total] = AMOUNTS.map((k) => (values[k] ? cents(values[k]) : null));
  return {
    SELLER_VAT: values.SELLER_VAT ? proven("SELLER_VAT", values.SELLER_VAT) : null,
    BUYER_VAT: values.BUYER_VAT ? proven("BUYER_VAT", values.BUYER_VAT) : null,
    IBAN: values.IBAN ? proven("IBAN", values.IBAN) : null,
    sums: net !== null && vat !== null && total !== null ? net + vat === total : null,
  };
}

/**
 * The companies on an invoice whose roles the page does not name: name and VAT number, in the
 * order they are printed; empty when the roles are known.
 * @param {Record<string, Field>} fields
 * @param {string} text
 * @returns {[string, string | null][]}
 */
export function companies(fields, text) {
  /** @type {[string, string | null][]} */
  const out = [];
  for (const [label, vat] of [
    ["SELLER", "SELLER_VAT"],
    ["BUYER", "BUYER_VAT"],
  ]) {
    const f = fields[label];
    if (f?.why === "role" && f.value) out.push([f.value, fields[vat]?.why === "role" ? fields[vat].value : null]);
  }
  if (out.length === 2 && bare(out[0][0]) === bare(out[1][0])) out.pop(); // one company read twice
  // one number read for both: whose is not known
  if (out.length === 2 && out[0][1] && out[1][1] && compact(out[0][1]) === compact(out[1][1]))
    out[0][1] = out[1][1] = null;
  const first = (/** @type {string} */ name) => places(text, name)[0] ?? text.length;
  return out.sort((a, b) => first(a[0]) - first(b[0]));
}
