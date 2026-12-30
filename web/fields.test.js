import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { boxesOf } from "./boxes.js";
import { cents, compact, csv, ibanValid, identifiers, vatCheck, vatValid } from "./fields.js";
import { assemble } from "./pdftext.js";

const cases = JSON.parse(readFileSync(new URL("../tests/fields_cases.json", import.meta.url), "utf8"));

test("VAT numbers, IBANs and amounts as in Python", () => {
  for (const [v, want] of Object.entries(cases.vat)) assert.equal(vatValid(v), want, v);
  for (const [v, want] of Object.entries(cases.vat_check)) assert.equal(vatCheck(v), want, v);
  for (const [v, want] of Object.entries(cases.iban)) assert.equal(ibanValid(v), want, v);
  for (const [v, want] of Object.entries(cases.compact)) assert.equal(compact(v), want, v);
  for (const [v, want] of Object.entries(cases.cents)) assert.equal(cents(v), want, v);
});

test("pieces become lines top to bottom, words joined where there is a gap", () => {
  const doc = assemble([
    {
      width: 600,
      height: 800,
      items: [
        { str: "Total", x: 10, y: 50, w: 30, h: 10 },
        { str: "1,00", x: 60, y: 50.5, w: 20, h: 10 },
        { str: "Invoice", x: 10, y: 10, w: 40, h: 10 },
      ],
    },
  ]);
  assert.equal(doc.text, "Invoice\nTotal 1,00");
  assert.deepEqual(boxesOf(doc.pieces, 14, 18), [{ page: 0, x: 60, y: 50.5, w: 20, h: 10 }]);
});

test("CSV quotes what needs quoting", () => {
  assert.equal(csv(["A", "B"], { A: "x, y", B: 'say "hi"' }), 'A,B\n"x, y","say ""hi"""\n');
});

test("identifiers in invoice texts as in Python", () => {
  for (const [text, want] of Object.entries(cases.identifiers)) assert.deepEqual(identifiers(text), want);
});

test("seller and buyer side by side are read one block after the other", () => {
  const row = (/** @type {number} */ y, /** @type {string} */ a, /** @type {string} */ b) => [
    { str: a, x: 40, y, w: 150, h: 10 },
    { str: b, x: 320, y, w: 150, h: 10 },
  ];
  const items = [
    ...row(50, "Seller:", "Buyer:"),
    ...row(63, "Mills Trading Ltd", "Greenwood Housing Association"),
    ...row(76, "21 Waterworks Road", "12 Green Lane"),
    ...row(89, "London SE1 4AA", "Brighton BN1 5LT"),
  ];
  const text = assemble([{ width: 595, height: 842, items }]).text;
  assert.equal(
    text,
    "Seller:\nMills Trading Ltd\n21 Waterworks Road\nLondon SE1 4AA\n" +
      "Buyer:\nGreenwood Housing Association\n12 Green Lane\nBrighton BN1 5LT",
  );
});

test("a table of labels and values keeps each label with its value", () => {
  const row = (/** @type {number} */ y, /** @type {string} */ a, /** @type {string} */ b) => [
    { str: a, x: 40, y, w: 80, h: 10 },
    { str: b, x: 200, y, w: 150, h: 10 },
  ];
  const items = [
    ...row(50, "Seller:", "Mills Trading Ltd"),
    ...row(63, "Buyer:", "Greenwood Housing Association"),
    ...row(76, "Invoice date:", "7 November 2026"),
  ];
  const lines = assemble([{ width: 595, height: 842, items }]).text.split("\n");
  assert.deepEqual(lines, [
    "Seller: Mills Trading Ltd",
    "Buyer: Greenwood Housing Association",
    "Invoice date: 7 November 2026",
  ]);
});

test("a column of amounts beside its labels is not cut off", () => {
  const row = (/** @type {number} */ y, /** @type {string} */ a, /** @type {string} */ b) => [
    { str: a, x: 300, y, w: 90, h: 10 },
    { str: b, x: 480, y, w: 50, h: 10 },
  ];
  const items = [
    ...row(50, "Net amount", "200.00"),
    ...row(63, "VAT at 20%", "40.00"),
    ...row(76, "Total due", "240.00"),
  ];
  const lines = assemble([{ width: 595, height: 842, items }]).text.split("\n");
  assert.deepEqual(lines, ["Net amount 200.00", "VAT at 20% 40.00", "Total due 240.00"]);
});
