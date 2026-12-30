/* Where a field's characters sit on the page: rectangles over the drawn PDF, from the pieces
   pdftext.js recorded. A piece's width is split evenly among its characters, the estimate the
   training data was labelled with too (scripts/render.mjs). Pure functions, no DOM. */

/**
 * @typedef {import("./pdftext.js").Piece} Piece
 * @typedef {{ page: number, x: number, y: number, w: number, h: number }} Box  PDF points, top left
 */

/**
 * The boxes covering characters [start, end), one per piece they fall in.
 * @param {Piece[]} pieces
 * @param {number} start
 * @param {number} end
 * @returns {Box[]}
 */
export function boxesOf(pieces, start, end) {
  /** @type {Box[]} */
  const out = [];
  for (const p of pieces) {
    const a = Math.max(start, p.start);
    const b = Math.min(end, p.end);
    if (a >= b) continue;
    const per = p.w / Math.max(1, p.end - p.start);
    out.push({ page: p.page, x: p.x + (a - p.start) * per, y: p.y, w: (b - a) * per, h: p.h });
  }
  return out;
}
