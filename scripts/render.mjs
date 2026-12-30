// Invoices from HTML to labelled text, the way the browser will see them.
//
//   node scripts/render.mjs <in.jsonl> <out.jsonl> [--pdf <dir>]
//
// Each input line is {"id", "lang", "layout", "html"} with every field value in a
// <span data-f="LABEL">. Chrome prints the page to an A4 PDF and reports the boxes of those spans;
// pdf.js (web/pdftext.js, the widget's own code) reads the PDF's text; each character is labelled
// with the field whose box holds it. Output lines: {"id", "lang", "layout", "text",
// "spans": [[start, end, label]], "values": {label: [whole values]}}; an invoice whose page is wider
// than A4 or with a marked field that got no span is dropped and listed. With --pdf the PDFs are
// kept too. Needs `npm install` and Chrome (CHROME=<path> if not in the usual place).
import { createReadStream, createWriteStream, mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { createInterface } from "node:readline";
import puppeteer from "puppeteer-core";
// the legacy build, which pdf.js asks for in Node; the widget loads the modern build of the same
// version (4.10.38), and both run the same text extraction
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs";
import { readPdf } from "../web/pdftext.js";

const PT_PER_PX = 0.75; // Chrome prints CSS pixels (1/96 in) as 0.75 PDF points (1/72 in)
const [input, output, ...rest] = process.argv.slice(2);
const pdfDir = rest[0] === "--pdf" ? rest[1] : null;
if (pdfDir) mkdirSync(pdfDir, { recursive: true });
mkdirSync(dirname(output), { recursive: true });

/** Zero page margins, so page k starts at k page heights in CSS pixels; the body pads instead. */
const PRINT_CSS = "@page { size: A4; margin: 0 } body { margin: 0; padding: 16mm 14mm; }";

/**
 * Spans of the text by where each character sits: an estimate (a piece's width split evenly
 * among its characters), then each span is moved onto the exact value the HTML had there.
 * @param {import("../web/pdftext.js").PdfText} doc
 * @param {{ f: string, text: string, x: number, y: number, w: number, h: number }[]} boxes CSS px
 * @returns {[number, number, string][]}
 */
function label(doc, boxes) {
  /** @type {(string | null)[]} */
  const chars = Array(doc.text.length).fill(null);
  const pageTop = (/** @type {number} */ p) => doc.pages.slice(0, p).reduce((s, pg) => s + pg.height, 0);
  for (const piece of doc.pieces) {
    const n = piece.end - piece.start;
    const cy = (pageTop(piece.page) + piece.y + piece.h * 0.6) / PT_PER_PX;
    for (let i = 0; i < n; i++) {
      const cx = (piece.x + (piece.w * (i + 0.5)) / n) / PT_PER_PX;
      const box = boxes.find((b) => cx >= b.x && cx <= b.x + b.w && cy >= b.y && cy <= b.y + b.h);
      if (box) chars[piece.start + i] = box.f;
    }
  }
  /** @type {[number, number, string][]} */
  const rough = [];
  for (let i = 0; i < chars.length; i++) {
    const f = chars[i];
    if (!f || /\s/.test(doc.text[i])) continue;
    const last = rough.at(-1);
    if (last && last[2] === f && /^[^\S\n]*$/.test(doc.text.slice(last[1], i))) last[1] = i + 1;
    else rough.push([i, i + 1, f]);
  }
  /** @type {[number, number, string][]} */
  const spans = [];
  for (const [s, e, f] of rough) {
    const exact = exactValue(
      doc.text,
      s,
      e,
      boxes.filter((b) => b.f === f).map((b) => b.text),
    );
    const span = exact ?? [s, e];
    if (!spans.some(([a, b]) => a < span[1] && span[0] < b)) spans.push([span[0], span[1], f]);
  }
  return spans.sort((a, b) => a[0] - b[0]);
}

/**
 * The occurrence of one of `values` that overlaps [s, e); a value printed across a line break
 * matches with any whitespace there.
 * @param {string} text
 * @param {number} s
 * @param {number} e
 * @param {string[]} values
 * @returns {[number, number] | null}
 */
function exactValue(text, s, e, values) {
  for (const raw of values) {
    const words = raw.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const pattern = new RegExp(escaped.join("\\s+"), "g");
    for (const m of text.matchAll(pattern)) {
      const at = m.index ?? 0;
      if (at < e && s < at + m[0].length) return [at, at + m[0].length];
    }
  }
  return null;
}

const browser = await puppeteer.launch({
  executablePath: process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage();
// measure the boxes in the layout that gets printed: print media, an A4 page's width
await page.setViewport({ width: 794, height: 1123 });
await page.emulateMediaType("print");
const out = createWriteStream(output, { encoding: "utf-8" });
let n = 0;
/** @type {string[]} */
const dropped = [];
for await (const line of createInterface({ input: createReadStream(input, "utf-8") })) {
  if (!line.trim()) continue;
  const doc = JSON.parse(line);
  await page.setContent(doc.html, { waitUntil: "load" });
  await page.addStyleTag({ content: PRINT_CSS });
  const { boxes, wide } = await page.evaluate(() => ({
    boxes: [...document.querySelectorAll("[data-f]")].flatMap((el) =>
      [...el.getClientRects()].map((r) => ({
        f: /** @type {HTMLElement} */ (el).dataset.f ?? "",
        text: el.textContent ?? "",
        x: r.left + scrollX,
        y: r.top + scrollY,
        w: r.width,
        h: r.height,
      })),
    ),
    // a page wider than A4 is shrunk to fit when printed, and the boxes no longer match
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  }));
  const pdf = await page.pdf({ format: "A4", printBackground: true, preferCSSPageSize: true });
  if (pdfDir) writeFileSync(`${pdfDir}/${doc.id}.pdf`, pdf);
  const read = await readPdf(pdfjs, new Uint8Array(pdf));
  const spans = label(read, boxes);
  /** @type {Record<string, string[]>} the whole value of every field as the HTML marks it */
  const values = {};
  for (const b of boxes) {
    const v = b.text.replace(/\s+/g, " ").trim();
    if (v && !(values[b.f] ??= []).includes(v)) values[b.f].push(v);
  }
  const missing = Object.keys(values).filter((f) => !spans.some((s) => s[2] === f));
  if (wide || missing.length) {
    dropped.push(`${doc.id}: ${wide ? "wider than A4" : `no span for ${missing.join(", ")}`}`);
    continue;
  }
  const row = { id: doc.id, lang: doc.lang, layout: doc.layout, text: read.text, spans, values };
  out.write(JSON.stringify(row) + "\n");
  if (++n % 200 === 0) console.log(`${n} rendered`);
}
out.end();
await browser.close();
console.log(`${n} rendered, ${dropped.length} dropped${dropped.length ? `:\n  ${dropped.join("\n  ")}` : ""}`);
