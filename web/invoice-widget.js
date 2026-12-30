/* The invoice widget: open a PDF (or an example), see its fields read and marked on the page.

   import { createInvoiceWidget } from "./invoice-widget.js";
   createInvoiceWidget(document.querySelector("#demo"));

   pdf.js reads the text and draws the pages; a small model running in the browser tags the
   fields; check digits and the sums are verified next to them. The PDF never leaves the page. */

import { boxesOf } from "./boxes.js";
import { DEFAULTS, FIELD_NAMES, readUrlOptions } from "./config.js";
import { csv, LABELS } from "./fields.js";
import { loadTagger } from "./model.js";
import { readDocument } from "./pdftext.js";
import { checks, companies, isInvoice, repair, review, shownValues } from "./review.js";

/** Why a field is not shown, in a few words next to it. */
const WHY = {
  unsure: "",
  "check digits": "✗ check digits",
  "not a date": "not a date",
  "a date": "looks like a date",
  sums: "net + VAT ≠ total",
  same: "same as the other party",
  role: "",
};
/** The rows of the parties: one row of companies in their place when the page does not say who is who. */
const PARTIES = ["SELLER", "SELLER_VAT", "BUYER", "BUYER_VAT"];

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * @param {HTMLElement} root
 * @param {Partial<import("./config.js").InvoiceOptions>} [options]
 */
export function createInvoiceWidget(root, options = {}) {
  const urlOpts = options.urlOptions === false ? {} : readUrlOptions(globalThis.location?.search ?? "");
  const opts = { ...DEFAULTS, ...options, ...urlOpts };

  const head = el("div", "iv-head");
  const examples = el("div", "iv-examples");
  examples.append(el("span", "iv-eyebrow", "Examples"));
  for (const ex of opts.examples) {
    const b = el("button", "iv-chip", ex.language);
    b.type = "button";
    // next to this module, so pages in other folders (translations) find them too
    const url = new URL(opts.examplesUrl + ex.url, import.meta.url).href;
    b.addEventListener("click", () => openUrl(url, b));
    examples.append(b);
  }
  const pick = el("label", "iv-open");
  const file = el("input");
  file.type = "file";
  file.accept = "application/pdf,.pdf";
  pick.append(file, el("span", "", "Open your own PDF"));
  head.append(examples, pick);

  const status = el(
    "p",
    "iv-status",
    "Pick an example or open an invoice. It is read on this page and not sent anywhere.",
  );
  status.setAttribute("aria-live", "polite");
  const result = el("div", "iv-result");
  result.hidden = true;
  const pages = el("div", "iv-pages");
  const side = el("div", "iv-side");
  const table = el("table", "iv-fields");
  const summary = el("p", "iv-sums");
  const actions = el("div", "iv-actions");
  const copy = el("button", "iv-btn", "Copy as JSON");
  copy.type = "button";
  const save = el("button", "iv-btn", "Download CSV");
  save.type = "button";
  actions.append(copy, save);
  side.append(table, summary, actions);
  result.append(pages, side);

  const debugBox = el("pre", "iv-debug");
  debugBox.hidden = !opts.debug;
  const t0 = performance.now();
  /** @param {string} line */
  const log = (line) => {
    if (opts.debug) debugBox.textContent += `${((performance.now() - t0) / 1000).toFixed(1)}s ${line}\n`;
  };
  root.replaceChildren(head, status, result, debugBox);

  /** @type {Promise<any> | null} */
  let pdfjs = null;
  /** @type {Promise<import("./model.js").Tagger> | null} */
  let tagger = null;
  /** @type {Record<string, string>} */
  let values = {};
  /** @type {Record<string, import("./review.js").Field>} */
  let fields = {};
  /** @type {[string, string | null][]} companies on the invoice, roles not named on the page */
  let firms = [];
  let run = 0;

  function loadPdfjs() {
    pdfjs ??= import(opts.pdfjsUrl).then((m) => {
      m.GlobalWorkerOptions.workerSrc = opts.pdfjsWorkerUrl;
      return m;
    });
    pdfjs.catch(() => (pdfjs = null));
    return pdfjs;
  }

  function loadModel() {
    if (tagger) return tagger;
    /** @type {Record<string, { loaded: number, total: number }>} */
    const files = {};
    tagger = loadTagger(
      opts,
      (p) => {
        if (p.status !== "progress" || !p.file || !p.total) return;
        files[p.file] = { loaded: p.loaded ?? 0, total: p.total };
        const all = Object.values(files);
        const done = all.reduce((s, f) => s + f.loaded, 0);
        const total = all.reduce((s, f) => s + f.total, 0);
        status.textContent = `Loading the model, once: ${Math.round(done / 1e6)} of ${Math.round(total / 1e6)} MB`;
      },
      log,
    );
    tagger.catch(() => (tagger = null));
    return tagger;
  }

  /**
   * @param {string} url
   * @param {HTMLButtonElement} [chip]
   */
  async function openUrl(url, chip) {
    for (const c of examples.querySelectorAll(".iv-chip")) c.classList.toggle("on", c === chip);
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      await read(new Uint8Array(await r.arrayBuffer()));
    } catch (err) {
      status.textContent = "That example could not be loaded.";
      log(`example failed: ${/** @type {Error} */ (err).message}`);
    }
  }

  /**
   * Show a message in place of any earlier result, if this run is still the latest.
   * @param {number} id
   * @param {string} message
   */
  function fail(id, message) {
    if (id !== run) return;
    status.textContent = message;
    result.hidden = true;
    pages.replaceChildren();
    values = {};
    fields = {};
    firms = [];
  }

  /** @param {Uint8Array} data */
  async function read(data) {
    const id = ++run;
    status.textContent = "Reading the PDF…";
    const model = loadModel();
    let doc;
    let text;
    let canvases;
    let more = "";
    try {
      const lib = await loadPdfjs();
      doc = await lib.getDocument({ data, isEvalSupported: false, standardFontDataUrl: opts.pdfjsFontsUrl }).promise;
      text = await readDocument(doc, opts.maxPages);
      if (!text.text.trim()) {
        fail(id, "This PDF has no text layer (a scan or a photo). This demo reads digital PDFs only.");
        return;
      }
      const [invoice, why] = isInvoice(text.text);
      if (!invoice) {
        log(`not an invoice: ${why}`);
        fail(id, "This doesn't look like an invoice. The model reads VAT invoices only.");
        return;
      }
      canvases = await drawPages(doc);
      more = doc.numPages > opts.maxPages ? ` (the first ${opts.maxPages} of ${doc.numPages} pages)` : "";
    } catch (err) {
      fail(id, "This file could not be read as a PDF.");
      log(`pdf failed: ${/** @type {Error} */ (err).message}`);
      return;
    } finally {
      doc?.destroy();
    }
    if (id !== run) return;
    pages.replaceChildren(...canvases.map((c) => c.wrap));
    result.hidden = false;
    table.replaceChildren();
    summary.textContent = "";
    status.textContent = "Reading the fields…";
    let tagged;
    try {
      const t = await model;
      if (id !== run) return;
      const start = performance.now();
      tagged = await t.tag(text.text);
      log(`tagged in ${Math.round(performance.now() - start)} ms`);
      if (id !== run) return;
      status.textContent = `Read in ${Math.round(performance.now() - start)} ms, in your browser${more}.`;
    } catch (err) {
      fail(id, "The model could not load in this browser.");
      log(`model failed: ${/** @type {Error} */ (err).message}`);
      return;
    }
    fields = review(text.text, tagged.spans, tagged.confidence, opts.threshold);
    values = shownValues(fields);
    firms = companies(fields, text.text);
    // boxes for what is shown: the model's repaired spans whose text is in the value, or where a
    // VAT number or IBAN found by its check digits stands
    const boxes = repair(text.text, tagged.spans).filter(
      (s) => values[s.label]?.includes(text.text.slice(s.start, s.end)) ?? false,
    );
    for (const label of Object.keys(values)) {
      if (boxes.some((s) => s.label === label)) continue;
      const start = text.text.indexOf(values[label]);
      if (start >= 0) boxes.push({ start, end: start + values[label].length, label });
    }
    for (const value of firms.flat()) {
      const start = value ? text.text.indexOf(value) : -1;
      if (value && start >= 0) boxes.push({ start, end: start + value.length, label: "COMPANY" });
    }
    drawBoxes(canvases, text, boxes);
    fillTable();
  }

  /**
   * The pages read (at most maxPages), each drawn to a canvas at the width of the pane.
   * @param {any} doc
   * @returns {Promise<{ wrap: HTMLDivElement }[]>}
   */
  async function drawPages(doc) {
    const out = [];
    const ratio = globalThis.devicePixelRatio || 1;
    for (let n = 1; n <= Math.min(doc.numPages, opts.maxPages); n++) {
      const page = await doc.getPage(n);
      const base = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: (900 / base.width) * ratio });
      const canvas = el("canvas", "iv-canvas");
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      const ctx = canvas.getContext("2d");
      await page.render({ canvasContext: ctx, viewport }).promise;
      const wrap = el("div", "iv-page");
      wrap.style.aspectRatio = `${base.width} / ${base.height}`;
      wrap.dataset.width = String(base.width);
      wrap.dataset.height = String(base.height);
      wrap.append(canvas);
      out.push({ wrap });
    }
    return out;
  }

  /**
   * @param {{ wrap: HTMLDivElement }[]} canvases
   * @param {import("./pdftext.js").PdfText} text
   * @param {import("./fields.js").Span[]} spans
   */
  function drawBoxes(canvases, text, spans) {
    for (const s of spans) {
      for (const b of boxesOf(text.pieces, s.start, s.end)) {
        const page = canvases[b.page];
        if (!page) continue;
        const w = Number(page.wrap.dataset.width);
        const h = Number(page.wrap.dataset.height);
        const box = el("span", "iv-box");
        box.dataset.field = s.label;
        box.style.left = `${(b.x / w) * 100}%`;
        box.style.top = `${(b.y / h) * 100}%`;
        box.style.width = `${(b.w / w) * 100}%`;
        box.style.height = `${(b.h / h) * 120}%`;
        box.title = FIELD_NAMES[s.label] ?? s.label;
        page.wrap.append(box);
      }
    }
  }

  function fillTable() {
    const ok = checks(values);
    const rows = LABELS.flatMap((label) => {
      if (firms.length && PARTIES.includes(label)) return label === "SELLER" ? [companiesRow()] : [];
      const tr = el("tr");
      tr.dataset.field = label;
      const check = /** @type {Record<string, boolean | null>} */ (ok)[label];
      const why = fields[label]?.why ?? "";
      const value = values[label]
        ? el("td", "iv-value", values[label])
        : el("td", "iv-missing", why ? "not sure" : "not found");
      tr.append(
        el("th", "", FIELD_NAMES[label]),
        value,
        el("td", "iv-check", check === true ? "✓ check digits" : (WHY[why] ?? "")),
      );
      tr.addEventListener("mouseenter", () => highlight(label, true));
      tr.addEventListener("mouseleave", () => highlight(label, false));
      return [tr];
    });
    table.replaceChildren(...rows);
    summary.textContent = ok.sums ? "Net + VAT = total ✓" : "";
  }

  /** The companies on the invoice, each with its VAT number, when the page does not name the roles. */
  function companiesRow() {
    const tr = el("tr");
    tr.dataset.field = "COMPANY";
    const td = el("td", "iv-value");
    for (const [name, vat] of firms) td.append(el("span", "iv-firm", vat ? `${name}, ${vat}` : name));
    tr.append(el("th", "", FIELD_NAMES.COMPANY), td, el("td", "iv-check", "roles not named"));
    tr.addEventListener("mouseenter", () => highlight("COMPANY", true));
    tr.addEventListener("mouseleave", () => highlight("COMPANY", false));
    return tr;
  }

  /** What is shown, as JSON and CSV: the fields, and the companies when their roles are not known. */
  function exported() {
    if (!firms.length) return values;
    return { ...values, COMPANIES: firms.map(([name, vat]) => (vat ? `${name} (${vat})` : name)).join("; ") };
  }

  /**
   * @param {string} label
   * @param {boolean} on
   */
  function highlight(label, on) {
    for (const b of pages.querySelectorAll(`.iv-box[data-field="${label}"]`)) b.classList.toggle("hot", on);
  }

  file.addEventListener("change", async () => {
    const f = file.files?.[0];
    file.value = ""; // the same file can be opened again
    if (!f) return;
    for (const c of examples.querySelectorAll(".iv-chip")) c.classList.remove("on");
    if (f.size > opts.maxBytes) {
      fail(++run, `That file is larger than ${Math.round(opts.maxBytes / 1e6)} MB.`);
      return;
    }
    await read(new Uint8Array(await f.arrayBuffer()));
  });
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(exported(), null, 2));
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Copy failed";
    }
    globalThis.setTimeout(() => (copy.textContent = "Copy as JSON"), 1600);
  });
  save.addEventListener("click", () => {
    const blob = new Blob([csv(firms.length ? [...LABELS, "COMPANIES"] : LABELS, exported())], { type: "text/csv" });
    const a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = `invoice-${values.NUMBER ?? "fields"}.csv`.replace(/[^\w.-]+/g, "-");
    a.click();
    globalThis.setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  return { openUrl, read, loadModel };
}
