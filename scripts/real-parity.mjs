// web/review.js on the cases of scripts/realset/parity_cases.py: the same fields, companies and
// invoice check as review.py for every invoice, with the model's real spans and confidences.
//
//   node scripts/real-parity.mjs cases.json
import { readFileSync } from "node:fs";

import { companies, isInvoice, review } from "../web/review.js";

const cases = JSON.parse(readFileSync(process.argv[2], "utf-8"));
let differ = 0;
for (const c of cases) {
  const spans = c.spans.map((/** @type {[number, number, string]} */ [start, end, label]) => ({ start, end, label }));
  const got = review(c.text, spans, c.confidence, c.threshold);
  const plain = Object.entries(got).map(([k, f]) => [k, { value: f.value, why: f.why }]);
  const js = JSON.stringify([plain.sort(), companies(got, c.text), isInvoice(c.text)]);
  const py = JSON.stringify([Object.entries(c.want).sort(), c.companies, c.is_invoice]);
  if (js !== py && ++differ <= 5) console.log(`${c.id}\n JS ${js}\n PY ${py}`);
}
console.log(`${cases.length - differ} of ${cases.length} invoices: the same as Python`);
process.exit(differ ? 1 : 0);
