// The widget's own code (web/model.js) on the invoices of an export's parity.json, in Node,
// compared span by span with what Python found (export.py). Needs transformers.js for Node:
//
//   npm install --prefix <dir> @huggingface/transformers@4.3.1
//   node scripts/js-parity.mjs artifacts/mmbert-small-invoice-extraction <dir>
import { readFileSync } from "node:fs";
import { basename, dirname, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [exportDir, prefix] = process.argv.slice(2);
const { loadTagger } = await import(new URL("../web/model.js", import.meta.url).href);
const { DEFAULTS } = await import(new URL("../web/config.js", import.meta.url).href);
const config = JSON.parse(readFileSync(resolve(exportDir, "config.json"), "utf-8"));
if (config.max_length !== DEFAULTS.maxLength || config.overlap !== DEFAULTS.overlap) {
  console.log(`config.json windows (${config.max_length}, ${config.overlap}) differ from web/config.js`);
  process.exit(1);
}
const transformersUrl = pathToFileURL(
  resolve(prefix, "node_modules/@huggingface/transformers/dist/transformers.node.mjs"),
).href;
const tagger = await loadTagger({
  transformersUrl,
  localModelPath: `${dirname(resolve(exportDir))}/`,
  modelId: basename(resolve(exportDir)),
  device: /** @type {any} */ ("cpu"),
});
const cases = JSON.parse(readFileSync(resolve(exportDir, "parity.json"), "utf-8"));
let same = 0;
let worst = 0; // the largest difference in a span's confidence
for (const c of cases) {
  const { spans, confidence } = await tagger.tag(c.text);
  const got = spans.map((s) => [s.start, s.end, s.label]);
  if (JSON.stringify(got) === JSON.stringify(c.spans)) {
    same++;
    confidence.forEach((v, i) => (worst = Math.max(worst, Math.abs(v - c.confidence[i]))));
  } else console.log("differs:", c.text.slice(0, 60).replace(/\n/g, " "), got, c.spans);
}
console.log(`${same} of ${cases.length} texts: the same spans as Python; confidence within ${worst.toFixed(4)}`);
process.exitCode = same === cases.length && worst < 0.01 ? 0 : 1;
