// The text pdf.js reads from PDFs, with the widget's own code, one JSON line per file:
//   node scripts/realset/pdf2text.mjs <out.jsonl> <file.pdf>...
import { readFileSync, writeFileSync } from "node:fs";
import { basename } from "node:path";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs";
import { readPdf } from "../../web/pdftext.js";
import { fileURLToPath } from "node:url";

// pdf.js's standard fonts, for PDFs that use them without embedding (Dolibarr does)
const FONTS = fileURLToPath(new URL("../../node_modules/pdfjs-dist/standard_fonts/", import.meta.url));

const [out, ...files] = process.argv.slice(2);
const lines = [];
for (const f of files) {
  const doc = await readPdf(pdfjs, new Uint8Array(readFileSync(f)), FONTS);
  lines.push(JSON.stringify({ id: basename(f, ".pdf"), text: doc.text }));
}
writeFileSync(out, lines.join("\n") + "\n");
console.log(`${files.length} PDFs read`);
