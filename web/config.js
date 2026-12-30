/* The widget's options, the example invoices and the support switches in the page URL. */

const TRANSFORMERS_URL = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.1/dist/transformers.min.js";
// The plain CPU build of the ONNX Runtime that transformers.js 4.3.1 bundles: WebKit 26 keeps
// compiling the bundled build after inference until iOS kills the tab (microsoft/onnxruntime#26827).
const ORT_WASM_URL =
  "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.0-dev.20260914-8d85527a0/dist/ort-wasm-simd-threaded";
const PDFJS_URL = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/pdf.min.mjs";
const PDFJS_WORKER_URL = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/pdf.worker.min.mjs";
const PDFJS_FONTS_URL = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/standard_fonts/";

/** @type {Record<string, string>} what each field is called in the table */
export const FIELD_NAMES = {
  SELLER: "Seller",
  SELLER_VAT: "Seller VAT no.",
  BUYER: "Buyer",
  BUYER_VAT: "Buyer VAT no.",
  NUMBER: "Invoice no.",
  ISSUE_DATE: "Issue date",
  DUE_DATE: "Due date",
  NET: "Net",
  VAT: "VAT",
  TOTAL: "Total",
  IBAN: "IBAN",
  COMPANY: "Companies",
};

/**
 * @typedef {{ language: string, url: string }} Example
 * @typedef {typeof DEFAULTS} InvoiceOptions
 */

export const DEFAULTS = {
  modelId: "balticml/mmbert-small-invoice-extraction",
  revision: "v1.2.0", // a tag on the Hub: the browser cache is keyed by URL, so updates must change it
  transformersUrl: TRANSFORMERS_URL,
  ortWasmUrl: ORT_WASM_URL, // without the extension: .mjs and .wasm
  pdfjsUrl: PDFJS_URL,
  pdfjsWorkerUrl: PDFJS_WORKER_URL,
  pdfjsFontsUrl: PDFJS_FONTS_URL, // the standard fonts, for PDFs that use them without embedding
  /** @type {"plain" | "bundled"} ONNX Runtime build when the model runs on WASM */
  wasmBuild: "plain",
  dtype: "q8",
  /** @type {"auto" | "webgpu" | "wasm"} WASM: a failed WebGPU start can leave ONNX Runtime unable
   * to start WASM in the same page */
  device: "wasm",
  /** @type {number | null} WASM threads; null: ONNX Runtime's default */
  threads: null,
  maxLength: 512, // tokens per window, as in training
  overlap: 32, // words shared by consecutive windows
  maxBytes: 10_000_000, // a PDF larger than this is not opened
  maxPages: 3, // pages read and drawn; one-page invoices are what the model was measured on
  threshold: 0.6, // below it a field is shown as "not sure" (evaluate.py chooses it on validation)
  debug: false,
  urlOptions: true,
  /** @type {string | null} e.g. "/artifacts/" to load an unpublished export during development */
  localModelPath: null,
  examplesUrl: "./examples/", // folder of the example PDFs, relative to invoice-widget.js
  /** @type {Example[]} test invoices in layouts the model was trained on (LLM-written; Dolibarr and
   * Odoo exports, other companies than in training); every company and number is made up */
  examples: [
    { language: "English", url: "test-en-00.pdf" },
    { language: "Polski", url: "test-pl-00.pdf" },
    { language: "Deutsch", url: "odoo-de-00.pdf" },
    { language: "Français", url: "dolibarr-fr-00.pdf" },
    { language: "Español", url: "dolibarr-es-00.pdf" },
    { language: "Lietuvių", url: "test-lt-00.pdf" },
  ],
};

/**
 * Switches for support, read from the page URL: ?debug shows a timing log, ?local=/path/ loads an
 * export from this server, ?threads=1 limits WASM threads, ?device=webgpu tries the GPU.
 * @param {string} search location.search
 * @returns {Partial<InvoiceOptions>}
 */
export function readUrlOptions(search) {
  const params = new URLSearchParams(search);
  /** @type {Partial<InvoiceOptions>} */
  const out = {};
  if (params.has("debug")) out.debug = true;
  const local = params.get("local");
  if (local?.startsWith("/")) out.localModelPath = local;
  const threads = Number(params.get("threads"));
  if (Number.isInteger(threads) && threads > 0 && threads <= 16) out.threads = threads;
  const device = params.get("device");
  if (device === "webgpu" || device === "wasm" || device === "auto") out.device = device;
  return out;
}
