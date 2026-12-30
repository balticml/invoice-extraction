/* The fields an invoice is read for, and the check digits of VAT numbers and IBANs. The same
   code as src/invoice_extraction/fields.py, metrics.py `amount` and rules.py `identifiers`
   (tests/fields_cases.json keeps them equal). */

export const LABELS = [
  "SELLER",
  "SELLER_VAT",
  "BUYER",
  "BUYER_VAT",
  "NUMBER",
  "ISSUE_DATE",
  "DUE_DATE",
  "NET",
  "VAT",
  "TOTAL",
  "IBAN",
];

/** @typedef {{ start: number, end: number, label: string }} Span */

export const IBAN_LENGTH = {
  GB: 22,
  PL: 28,
  DE: 22,
  FR: 27,
  ES: 24,
  LT: 20,
  IT: 27,
  PT: 25,
  NL: 18,
  SE: 24,
  DK: 18,
  NO: 15,
  CZ: 24,
  SK: 24,
  HU: 28,
  RO: 24,
  HR: 21,
  SI: 19,
  FI: 18,
  EE: 20,
  LV: 21,
  BG: 22,
  GR: 27,
  UA: 29,
  AT: 20,
  BE: 16,
  IE: 22,
  LU: 20,
};

/** @param {string} text */
export const compact = (text) => text.replace(/[\s.\-]/g, "").toUpperCase();

/** @param {string} digits */
function mod97(digits) {
  let rest = 0;
  for (const ch of digits) rest = (rest * 10 + Number(ch)) % 97;
  return rest;
}

/** @param {string} text */
export function ibanValid(text) {
  const iban = compact(text);
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$/.test(iban)) return false;
  const want = /** @type {Record<string, number>} */ (IBAN_LENGTH)[iban.slice(0, 2)];
  if (want && want !== iban.length) return false;
  const moved = iban.slice(4) + iban.slice(0, 4);
  return mod97([...moved].map((ch) => parseInt(ch, 36)).join("")) === 1;
}

/** @param {string} body */
const plDigit = (body) => [...body].reduce((s, d, i) => s + Number(d) * [6, 5, 7, 2, 3, 4, 5, 6, 7][i], 0) % 11;

/** @param {string} body */
function deDigit(body) {
  let product = 10;
  for (const d of body) {
    const total = (Number(d) + product) % 10 || 10;
    product = (2 * total) % 11;
  }
  return (11 - product) % 10;
}

/** @param {string} body */
function ltDigit(body) {
  for (const start of [1, 3]) {
    const rest = [...body].reduce((s, d, i) => s + Number(d) * (((start + i - 1) % 9) + 1), 0) % 11;
    if (rest !== 10) return rest;
  }
  return 0;
}

/**
 * @param {string} body
 * @param {number[]} weights
 */
const weighted = (body, weights) =>
  [...body].slice(0, weights.length).reduce((s, d, i) => s + Number(d) * weights[i], 0);

/** @param {string} digits */
function luhn(digits) {
  let total = 0;
  [...digits].reverse().forEach((ch, i) => {
    const d = Number(ch) * (i % 2 ? 2 : 1);
    total += d > 9 ? d - 9 : d;
  });
  return total % 10 === 0;
}

/** @param {string} body ISO 7064 MOD 11,10 (the Croatian OIB) */
function mod1110(body) {
  let a = 10;
  for (const d of body) {
    a = (a + Number(d)) % 10 || 10;
    a = (a * 2) % 11;
  }
  return (11 - a) % 10;
}

/** @param {string} body */
function atDigit(body) {
  let s = 0;
  [...body].forEach((ch, i) => {
    const d = Number(ch) * (i % 2 ? 2 : 1);
    s += Math.floor(d / 10) + (d % 10);
  });
  return (10 - ((s + 4) % 10)) % 10;
}

/** @param {string} b */
function nlValid(b) {
  if ((weighted(b, [9, 8, 7, 6, 5, 4, 3, 2]) - Number(b[8])) % 11 === 0) return true;
  // sole traders since 2020: ISO 7064 mod 97 over "NL" and the number, letters as 10..35
  return mod97([...("NL" + b)].map((ch) => parseInt(ch, 36)).join("")) === 1;
}

/** @param {string} body */
function bgDigit(body) {
  const r = weighted(body, [1, 2, 3, 4, 5, 6, 7, 8]) % 11;
  return r === 10 ? (weighted(body, [3, 4, 5, 6, 7, 8, 9, 10]) % 11) % 10 : r;
}

const n = (/** @type {string} */ b, /** @type {number} */ i) => Number(b[i]);

/** @type {Record<string, [RegExp, (b: string) => boolean]>} country: (body shape, check), as fields.py */
const VAT_RULES = {
  PL: [/^\d{10}$/, (b) => plDigit(b.slice(0, 9)) === n(b, 9)],
  DE: [/^\d{9}$/, (b) => deDigit(b.slice(0, 8)) === n(b, 8)],
  FR: [/^\d{11}$/, (b) => Number(b.slice(0, 2)) === (12 + 3 * Number(BigInt(b.slice(2)) % 97n)) % 97],
  LT: [/^(\d{9}|\d{12})$/, (b) => ltDigit(b.slice(0, -1)) === Number(b.at(-1))],
  GB: [/^\d{9}$/, (b) => [0, 42, 55].includes((weighted(b, [8, 7, 6, 5, 4, 3, 2]) + Number(b.slice(7))) % 97)],
  ES: [/^[A-Z0-9]\d{7}[A-Z0-9]$/, () => true], // NIF/CIF: the check letter has 3 regimes
  IT: [/^\d{11}$/, luhn],
  PT: [
    /^\d{9}$/,
    (b) => {
      const r = weighted(b, [9, 8, 7, 6, 5, 4, 3, 2]) % 11;
      return (r < 2 ? 0 : 11 - r) === n(b, 8);
    },
  ],
  NL: [/^\d{9}B\d{2}$/, nlValid],
  BE: [/^[01]\d{9}$/, (b) => 97 - (Number(b.slice(0, 8)) % 97) === Number(b.slice(8))],
  SE: [/^\d{10}01$/, (b) => luhn(b.slice(0, 10))],
  DK: [/^\d{8}$/, (b) => weighted(b, [2, 7, 6, 5, 4, 3, 2, 1]) % 11 === 0],
  NO: [/^\d{9}(?:MVA)?$/, (b) => (11 - (weighted(b, [3, 2, 7, 6, 5, 4, 3, 2]) % 11)) % 11 === n(b, 8)],
  FI: [
    /^\d{8}$/,
    (b) => {
      const r = weighted(b, [7, 9, 10, 5, 8, 4, 2]) % 11;
      return (r === 0 ? 0 : 11 - r) === n(b, 7);
    },
  ],
  EE: [/^10\d{7}$/, (b) => (10 - (weighted(b, [3, 7, 1, 3, 7, 1, 3, 7]) % 10)) % 10 === n(b, 8)],
  CZ: [/^\d{8,10}$/, (b) => b.length > 8 || (11 - (weighted(b, [8, 7, 6, 5, 4, 3, 2]) % 11)) % 10 === n(b, 7)],
  SK: [/^\d{10}$/, (b) => Number(BigInt(b) % 11n) === 0],
  HU: [/^\d{8}$/, (b) => (10 - (weighted(b, [9, 7, 3, 1, 9, 7, 3]) % 10)) % 10 === n(b, 7)],
  RO: [
    /^\d{2,10}$/,
    (b) =>
      ((weighted(b.slice(0, -1).padStart(9, "0"), [7, 5, 3, 2, 1, 7, 5, 3, 2]) * 10) % 11) % 10 === Number(b.at(-1)),
  ],
  HR: [/^\d{11}$/, (b) => mod1110(b.slice(0, 10)) === n(b, 10)],
  SI: [/^[1-9]\d{7}$/, () => true], // shape only
  LV: [/^\d{11}$/, () => true], // shape only
  BG: [/^\d{9,10}$/, (b) => b.length === 10 || bgDigit(b) === n(b, 8)],
  EL: [/^\d{9}$/, (b) => (weighted(b, [256, 128, 64, 32, 16, 8, 4, 2]) % 11) % 10 === n(b, 8)],
  AT: [/^U\d{8}$/, (b) => atDigit(b.slice(1, 8)) === n(b, 8)],
};

/**
 * A VAT number of a country in VAT_RULES whose check digits hold (shape alone for ES, SI, LV); a
 * bare 10-digit NIP counts as Polish.
 * @param {string} text
 */
export function vatValid(text) {
  let v = compact(text);
  if (/^\d{10}$/.test(v)) v = `PL${v}`;
  const rule = VAT_RULES[v.slice(0, 2)];
  const body = v.slice(2);
  return Boolean(rule) && rule[0].test(body) && rule[1](body);
}

/** @type {Record<string, RegExp>} the bodies a rule accepts by shape alone, as fields.py */
const SHAPE_ONLY = { ES: /^.*$/, SI: /^.*$/, LV: /^.*$/, CZ: /^\d{9,10}$/, BG: /^\d{10}$/ };

/**
 * Whether a check-digit algorithm verified a VAT number as printed: with its country prefix,
 * that country's; without one, any country's whose shape it has. A number `vatCheck` accepts by
 * shape alone is not proven (as fields.py `vat_proven`).
 * @param {string} text
 */
export function vatProven(text) {
  const v = compact(text);
  const tries = v.slice(0, 2) in VAT_RULES ? [[v.slice(0, 2), v.slice(2)]] : Object.keys(VAT_RULES).map((c) => [c, v]);
  return tries.some(([c, body]) => VAT_RULES[c][0].test(body) && VAT_RULES[c][1](body) && !SHAPE_ONLY[c]?.test(body));
}

/**
 * Whether a VAT number as printed passes a check: with its country prefix, that country's;
 * without one, any country whose shape it has; null when no country's shape fits (as fields.py
 * `vat_check`).
 * @param {string} text
 * @returns {boolean | null}
 */
export function vatCheck(text) {
  const v = compact(text);
  if (v.slice(0, 2) in VAT_RULES) return vatValid(v);
  const fits = Object.values(VAT_RULES).filter(([shape]) => shape.test(v));
  return fits.length ? fits.some(([, check]) => check(v)) : null;
}

/**
 * 1 234,56 / 1.234,56 / 1,234.56 / 1234.56 → 123456 (cents): the last separator before two final
 * digits is the decimal one.
 * @param {string} text
 * @returns {number | null}
 */
export function cents(text) {
  const digits = text.replace(/[^\d.,]/g, "");
  if (!/\d/.test(digits)) return null;
  const m = digits.match(/^(.*?)[.,](\d{2})$/);
  const whole = (m ? m[1] : digits).replace(/\D/g, "") || "0";
  return Number(whole) * 100 + (m ? Number(m[2]) : 0);
}

// not inside a word, by Unicode letters and digits (as rules.py)
export const VAT =
  /(?<![\p{L}\p{N}])(?:GB|PL|DE|FR|ES|LT|IT|PT|NL|BE|SE|DK|NO|FI|EE|CZ|SK|HU|RO|HR|SI|LV|BG|EL|ATU)?\s?[0-9A-Z][0-9 -]{7,15}[0-9A-Z](?:B\d{2}|\s?MVA)?(?![\p{L}\p{N}])/gu;
const IBAN = /(?<![\p{L}\p{N}])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{2,4}){3,8}(?![\p{L}\p{N}])/gu;

/**
 * The longest run of whole groups of `found` that is valid, the earliest on a tie (as rules.py
 * `valid_part`): a match can take in a neighbouring group.
 * @param {string} found
 * @param {(s: string) => boolean} valid
 * @returns {string | null}
 */
export function validPart(found, valid) {
  const groups = [...found.matchAll(/\S+/g)].map((m) => [m.index ?? 0, (m.index ?? 0) + m[0].length]);
  for (let n = groups.length; n > 0; n--) {
    for (let a = 0; a + n <= groups.length; a++) {
      const part = found.slice(groups[a][0], groups[a + n - 1][1]);
      if (valid(part)) return part;
    }
  }
  return null;
}

/**
 * The VAT numbers (seller's first, then buyer's) and the IBAN whose check digits hold, as
 * rules.py `identifiers` finds them.
 * @param {string} text
 * @returns {Record<string, string>}
 */
export function identifiers(text) {
  /** @type {string[]} */
  const vats = [];
  for (const m of text.matchAll(VAT)) {
    const v = validPart(m[0], vatValid);
    if (v && !vats.some((x) => x.replace(/\W/g, "") === v.replace(/\W/g, ""))) vats.push(v);
  }
  /** @type {Record<string, string>} */
  const out = {};
  if (vats[0]) out.SELLER_VAT = vats[0];
  if (vats[1]) out.BUYER_VAT = vats[1];
  const iban = [...text.matchAll(IBAN)].map((m) => validPart(m[0], ibanValid)).find(Boolean);
  if (iban) out.IBAN = iban;
  return out;
}

/**
 * Rows of a CSV file: the header and one row of values, quoted where needed.
 * @param {string[]} fields
 * @param {Record<string, string>} values
 */
export function csv(fields, values) {
  /** @param {string} s */
  const cell = (s) => (/[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
  return `${fields.join(",")}\n${fields.map((f) => cell(values[f] ?? "")).join(",")}\n`;
}
