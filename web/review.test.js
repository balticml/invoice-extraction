import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { vatCheck } from "./fields.js";
import { checks, companies, isInvoice, proven, review } from "./review.js";

const cases = JSON.parse(readFileSync(new URL("../tests/fields_cases.json", import.meta.url), "utf-8"));

test("each field shown or not sure, as in Python (review.py)", () => {
  for (const c of cases.review) {
    const spans = c.spans.map((/** @type {[number, number, string]} */ [start, end, label]) => ({ start, end, label }));
    const got = review(c.text, spans, c.confidence, 0.5);
    const plain = Object.fromEntries(Object.entries(got).map(([k, f]) => [k, { value: f.value, why: f.why }]));
    assert.deepEqual(plain, c.want, c.text.slice(0, 60));
    assert.deepEqual(companies(got, c.text), c.companies, c.text.slice(0, 60));
  }
});

test("only check digits earn the check mark, as in Python", () => {
  for (const c of cases.checks) assert.deepEqual(checks(c.values), c.want, JSON.stringify(c.values));
  const ok = checks({ NET: "1 000,00", VAT: "230,00", TOTAL: "1 230,00", IBAN: "GB00" });
  assert.deepEqual(ok, { SELLER_VAT: null, BUYER_VAT: null, IBAN: false, sums: true });
  assert.equal(checks({ NET: "10", VAT: "2", TOTAL: "13" }).sums, false);
  assert.ok(proven("SELLER_VAT", "00743110157")); // Italy's, written without "IT"
  // shown by review (a shape some country has), yet no check digit proved them
  for (const shapeOnly of ["1234567891", "CZ123456789", "BG1234567890", "ESA1234567B", "SI51234567"]) {
    assert.equal(vatCheck(shapeOnly), true, shapeOnly);
    assert.ok(!proven("BUYER_VAT", shapeOnly), shapeOnly);
  }
  assert.ok(!proven("SELLER_VAT", "5260250275")); // a NIP with a changed digit
});

test("documents that are not invoices are told apart, as in Python", () => {
  for (const [text, want] of Object.entries(cases.is_invoice))
    assert.deepEqual(isInvoice(text), want, text.slice(0, 40));
});
