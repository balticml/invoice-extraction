/* The text of a PDF in reading order, with where each piece sits: one function for the browser
   (the widget) and for Node (scripts/render.mjs, which makes the training data), so the model is
   trained on exactly the text it is given in use.

   A page is read block by block (`blocks`: seller and buyer printed side by side come one after
   the other, not interleaved line by line); in a block, pieces on one baseline form a line and
   lines run top to bottom. Pages are separated by a blank line. Two pieces on a line are joined
   by a space when there is a visible gap between them. */

/**
 * @typedef {{ start: number, end: number, page: number, x: number, y: number, w: number, h: number }} Piece
 *   characters [start, end) of the text; x, y (top), w, h in PDF points, origin top left
 * @typedef {{ text: string, pieces: Piece[], pages: { width: number, height: number }[] }} PdfText
 * @typedef {{ str: string, x: number, y: number, w: number, h: number }} Item
 */

/**
 * Lines of one page from pdf.js text items, as the reading order needs them.
 * @param {Item[]} items
 * @returns {Item[][]}
 */
function lines(items) {
  const sorted = items.filter((it) => it.str.trim()).sort((a, b) => a.y - b.y || a.x - b.x);
  /** @type {Item[][]} */
  const out = [];
  for (const it of sorted) {
    const line = out.at(-1);
    const base = line?.[0];
    if (line && base && Math.abs(it.y - base.y) < Math.max(base.h, it.h) * 0.5) line.push(it);
    else out.push([it]);
  }
  for (const line of out) line.sort((a, b) => a.x - b.x);
  return out;
}

/**
 * Blocks of one page in reading order: a simplified recursive XY-cut. A region is first cut
 * across at its widest empty band taller than three quarters of a line (between sections); a
 * region without one is cut in two side by side where a band of empty page runs through its
 * whole height and both sides are running text (seller | buyer, address | invoice details).
 * Tables stay whole: a side that is a column of numbers or of short "label:" cells is never cut
 * off, so a label keeps its value on one line.
 * @param {Item[]} items
 * @returns {Item[][]}
 */
function blocks(items) {
  const kept = items.filter((it) => it.str.trim());
  if (!kept.length) return [];
  const hs = kept.map((it) => it.h).sort((a, b) => a - b);
  const h = hs[Math.floor(hs.length / 2)] || 10;
  return cut(kept, h);
}

/**
 * Empty bands between the items' extents along one axis, widest first.
 * @param {Item[]} items
 * @param {(it: Item) => [number, number]} extent
 * @param {number} min
 * @returns {number[]} the middle of each band
 */
function gaps(items, extent, min) {
  const spans = items.map(extent).sort((a, b) => a[0] - b[0]);
  /** @type {[number, number][]} */
  const out = [];
  let end = spans[0][1];
  for (const [a, b] of spans.slice(1)) {
    if (a - end >= min) out.push([a - end, (a + end) / 2]);
    end = Math.max(end, b);
  }
  return out.sort((p, q) => q[0] - p[0]).map((p) => p[1]);
}

const WORD = /\p{L}{2,}/gu;

/**
 * Running text: at least two lines with two or more words, and not a column of labels (most
 * lines ending in ":").
 * @param {Item[]} side
 */
function isText(side) {
  const rows = lines(side).map((line) =>
    line
      .map((it) => it.str)
      .join(" ")
      .trim(),
  );
  const wordy = rows.filter((r) => (r.match(WORD) ?? []).length >= 2).length;
  const labels = rows.filter((r) => r.endsWith(":")).length;
  return rows.length >= 2 && wordy >= 2 && labels * 2 < rows.length;
}

/**
 * @param {Item[]} items
 * @param {number} h the page's usual text height
 * @returns {Item[][]}
 */
function cut(items, h) {
  if (items.length < 2) return [items];
  const across = (/** @type {number} */ y) => [
    ...cut(
      items.filter((it) => it.y + it.h / 2 < y),
      h,
    ),
    ...cut(
      items.filter((it) => it.y + it.h / 2 >= y),
      h,
    ),
  ];
  // sections first: a wide empty band across the region
  const [y] = gaps(items, (it) => [it.y, it.y + it.h], h * 0.75);
  if (y !== undefined) return across(y);
  for (const x of gaps(items, (it) => [it.x, it.x + it.w], h * 1.5)) {
    const left = items.filter((it) => it.x + it.w / 2 < x);
    const right = items.filter((it) => it.x + it.w / 2 >= x);
    if (isText(left) && isText(right)) return [...cut(left, h), ...cut(right, h)];
  }
  return [items];
}

/**
 * The text and pieces of pages already reduced to items.
 * @param {{ width: number, height: number, items: Item[] }[]} pages
 * @returns {PdfText}
 */
export function assemble(pages) {
  let text = "";
  /** @type {Piece[]} */
  const pieces = [];
  pages.forEach((page, p) => {
    if (p > 0) text += "\n\n";
    blocks(page.items)
      .flatMap((b) => lines(b))
      .forEach((line, l) => {
        if (l > 0) text += "\n";
        line.forEach((it, i) => {
          const prev = line[i - 1];
          if (prev && it.x - (prev.x + prev.w) > it.h * 0.15 && !text.endsWith(" ")) text += " ";
          const str = it.str.replace(/\s+/g, " ");
          pieces.push({
            start: text.length,
            end: text.length + str.length,
            page: p,
            x: it.x,
            y: it.y,
            w: it.w,
            h: it.h,
          });
          text += str;
        });
      });
  });
  return { text, pieces, pages: pages.map(({ width, height }) => ({ width, height })) };
}

/**
 * Read a PDF with pdf.js (the module, already loaded).
 * @param {any} pdfjs the pdf.js module
 * @param {Uint8Array} data
 * @param {string} [standardFontDataUrl] where pdf.js finds the 14 standard fonts a PDF may use
 *   without embedding them; without it their widths are estimated
 * @returns {Promise<PdfText>}
 */
export async function readPdf(pdfjs, data, standardFontDataUrl) {
  return readDocument(await pdfjs.getDocument({ data, isEvalSupported: false, standardFontDataUrl }).promise);
}

/**
 * The product of two PDF transforms [a, b, c, d, e, f] (as pdf.js Util.transform).
 * @param {number[]} m
 * @param {number[]} t
 */
const times = (m, t) => [
  m[0] * t[0] + m[2] * t[1],
  m[1] * t[0] + m[3] * t[1],
  m[0] * t[2] + m[2] * t[3],
  m[1] * t[2] + m[3] * t[3],
  m[0] * t[4] + m[2] * t[5] + m[4],
  m[1] * t[4] + m[3] * t[5] + m[5],
];

/**
 * The text of a document pdf.js has opened (the widget also draws its pages). Positions go
 * through the page's viewport, so a page saved rotated reads as it is shown.
 * @param {any} doc a pdf.js PDFDocumentProxy
 * @param {number} [maxPages] read only the first pages
 * @returns {Promise<PdfText>}
 */
export async function readDocument(doc, maxPages = Infinity) {
  const pages = [];
  for (let n = 1; n <= Math.min(doc.numPages, maxPages); n++) {
    const page = await doc.getPage(n);
    const viewport = page.getViewport({ scale: 1 });
    const { width, height } = viewport;
    const content = await page.getTextContent();
    const items = content.items
      .filter((/** @type {any} */ it) => typeof it.str === "string")
      .map((/** @type {any} */ it) => {
        const t = times(viewport.transform, it.transform);
        const h = Math.hypot(t[2], t[3]) || it.height;
        return { str: it.str, x: t[4], y: t[5] - h, w: it.width, h };
      });
    pages.push({ width, height, items });
  }
  return assemble(pages);
}
