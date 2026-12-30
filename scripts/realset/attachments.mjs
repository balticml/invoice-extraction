// The e-invoice XML embedded in ZUGFeRD / Factur-X PDFs, one JSON line per file:
//   node scripts/realset/attachments.mjs <out.jsonl> <file.pdf>...
import { readFileSync, writeFileSync } from "node:fs";
import { basename } from "node:path";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs";

const [out, ...files] = process.argv.slice(2);
const lines = [];
for (const f of files) {
  const doc = await pdfjs.getDocument({ data: new Uint8Array(readFileSync(f)), isEvalSupported: false }).promise;
  const attachments = (await doc.getAttachments()) ?? {};
  const xml = Object.values(attachments).find((a) => /\.xml$/i.test(a.filename));
  lines.push(JSON.stringify({ id: basename(f, ".pdf"), xml: xml ? new TextDecoder().decode(xml.content) : null }));
  await doc.destroy();
}
writeFileSync(out, lines.join("\n") + "\n");
console.log(`${files.length} PDFs, ${lines.filter((l) => !l.includes('"xml":null')).length} with an XML`);
