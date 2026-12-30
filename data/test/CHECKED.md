# Test set: hand check of field labels

All 60 invoices in `html.jsonl` checked by hand on 2026-11-07 with `scripts/check_test.py`
(the PDF text next to the `data-f` spans). Rules: every field the invoice shows is marked at least
once; each span holds exactly the value (no label, no currency); SELLER/BUYER and ISSUE/DUE dates
not swapped; NET/VAT/TOTAL are the invoice sums (net + VAT = total checked for all 60). Fixes touch
only the `data-f` markup, never the visible text.

## Changed
- test-fr-00 — SELLER_VAT `FR39672141915` and BUYER_VAT `GB941701246` wrapped — shown after "TVA", were unmarked.
- test-es-06 — BUYER `Abogados Martínez & Asociados S.C.` wrapped — shown after "Cliente:", was unmarked.
- test-fr-07 — NET, VAT, TOTAL spans tightened to `1 357,50`, `271,50`, `1 629,00` — they included " €".

## Field genuinely missing
- test-de-05 — no VAT number for seller or buyer anywhere on the invoice; SELLER_VAT and BUYER_VAT stay unmarked.

## Doubtful (labels correct, invoice text inconsistent; not edited)
- test-lt-04 — header line "Prekės kaina (neto) 10 000,00 €" contradicts the net sum 7 000,00 (VAT 1 470,00, total 8 470,00 are consistent with 7 000). Drop if contradictions disqualify.
- test-pl-07 — VAT 3 003,50 is not 23% of net 13 050,00 (that is 3 001,50); net + VAT = total holds.
- test-lt-01 — BUYER is "Užsakovo Tiekėjas" ("customer's supplier"), a label-like phrase in the buyer slot; usable as written.
