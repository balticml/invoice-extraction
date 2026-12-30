# invoice-extraction

Invoice fields from a PDF, in the browser: seller and buyer with their VAT numbers, invoice
number, issue and due dates, net, VAT and total, and the IBAN, in the 24 languages of the EU,
Norway and Ukraine. pdf.js reads the PDF's text; the first 12 of mmBERT-small's 22 layers,
fine-tuned to tag the words of each field, find the values; rules check what can be checked: the
check digits of VAT numbers (25 countries) and of the IBAN, and that the sums add up. A field it
is not sure of is left empty, and a document that is not an invoice is not read. Measured on PDFs
from invoicing tools it never trained on: 1% or less of the fields show a wrong value.

- Live demo: [balticml.eu/demos/invoice-extraction](https://balticml.eu/demos/invoice-extraction/)
- Model: [huggingface.co/balticml/mmbert-small-invoice-extraction](https://huggingface.co/balticml/mmbert-small-invoice-extraction)
  (ONNX int8, 47.7 MB plus a 9.3 MB tokenizer)

## The problem

Accounts payable still types invoices into a system: who sent it, its number, when it is due,
how much, to which account. An LLM can read an invoice, but every invoice then goes to someone
else's server, at a price per page. Invoices from a business's own systems are digital PDFs with
a text layer, so the text is there for free; what is left is to know which words are which
field, a job a small model does on the device that opens the file.

## Results

"Right": a field's value equals the invoice's after normalising (amounts as numbers,
identifiers without spaces, names and dates with whitespace collapsed and case ignored); a field
the system leaves out is wrong, a field the invoice does not have is not scored. "Invoices
right": every field of the invoice right. "Wrong, shown": a value the widget shows that is not
the invoice's; "not sure": a field it leaves empty (confidence below the threshold chosen on
validation, check digits, a date that is not one, sums that do not add up). Time per invoice: the
model's is the median of 20 passes over 20 test invoices after 3 warm-up passes, on four CPU
threads through ONNX Runtime; the LLM's is the median over the invoices, on an RTX 5070 Ti.

**v1.2.2: PDFs from invoicing tools, int8 in the browser, as the widget shows them**

`scripts/realset/score.py` on the browser export (model v1.2.0), threshold 0.6, with the rules of
v1.2.2 (`results/real-v1.2.2.txt`); the later widget releases do not change the fields counted
here. "Not sure" includes the seller and buyer of invoices whose page does not name the roles;
the last column is what the widget lists in their place: names that are one of the two parties'.

| set | used for | invoices | fields | right | wrong, shown | not sure | companies listed: right / wrong |
|---|---|---|---|---|---|---|---|
| InvoiceGenerator, 3 languages | test, fresh | 36 | 383 | 333 (86.9) | 4 (1.0) | 46 | none listed |
| Invoice Ninja, 6 designs, 23 languages | test | 63 | 678 | 446 (65.8) | 2 (0.3) | 230 | 91 / 8 |
| Fakturownia | test | 20 | 220 | 190 (86.4) | 0 (0.0) | 30 | 12 / 0 |
| Mustang | test | 3 | 20 | 12 (60.0) | 0 (0.0) | 8 | 5 / 0 |
| InvoiceShelf, 3 templates, 24 languages | rules tuned on it | 72 | 746 | 609 (81.6) | 1 (0.1) | 136 | 58 / 6 |
| Invoice Ninja, 5 other designs | rules tuned on it | 54 | 575 | 499 (86.8) | 3 (0.5) | 73 | 29 / 5 |
| ZUGFeRD samples (FeRD) | rules tuned on it | 23 | 199 | 112 (56.3) | 10 (5.0) | 77 | 30 / 11 |
| Dolibarr, other companies | trained on the tool | 21 | 231 | 231 (100.0) | 0 (0.0) | 0 | none listed |
| Odoo, other companies | trained on the tool | 18 | 180 | 126 (70.0) | 0 (0.0) | 54 | 36 / 0 |
| LLM-written, checked by hand | close to training | 60 | 658 | 571 (86.8) | 6 (0.9) | 81 | 26 / 0 |

How the sets were kept apart. The model (v1.2.0) never trained on the first seven. InvoiceShelf
was the fresh test of v1.2.0 (460 right, 6 wrong of 746, `results/real-v1.2.txt`); the rules of
v1.2.1 and v1.2.2 were written on its mistakes, so it is a development set, like Invoice Ninja's
five development designs and the FeRD samples. InvoiceGenerator (`scripts/realset/igen.py`) was
made after the rules of v1.2.1 were fixed and scored once (331 right, 4 wrong,
`results/real-v1.2.1.txt`; 333 with the one rule v1.2.2 adds, chosen on the development sets).
Invoice Ninja's six test designs were looked at once, when the role check of v1.2.0 was chosen;
Fakturownia and Mustang never.

The tables below are written by `invoice-report` from `results/v1.1/`. They describe v1.1, the
six-language model, the last one scored set by set and against the LLM baseline. Only the last
table has a row of the published model (v1.2.0, `results/export.json`): its export scored with
`rules.combine` on the LLM-written invoices, not with the widget's rules of the table above.

<!-- RESULTS:BEGIN -->
**v1.1: PDFs from invoicing tools, int8 in the browser, as the widget showed them**

| layout | trained on it | fields | right | wrong, shown | not sure |
|---|---|---|---|---|---|
| Dolibarr | yes (other companies) | 231 | 218 (94.4) | 0 (0.0) | 13 |
| Odoo | yes (other companies) | 180 | 161 (89.4) | 0 (0.0) | 19 |
| Fakturownia | no | 220 | 194 (88.2) | 10 (4.5) | 16 |
| ZUGFeRD samples (FeRD) | no | 199 | 63 (31.7) | 70 (35.2) | 66 |
| Mustang | no | 20 | 4 (20.0) | 10 (50.0) | 6 |

**v1.1: a layout it never saw, then five examples of it (PyTorch)**

| layout left out | training | test invoices | right | wrong, shown | not sure |
|---|---|---|---|---|---|
| ZUGFeRD samples (FeRD) | without it | 18 | 56 (35.9) | 47 (30.1) | 53 |
| ZUGFeRD samples (FeRD) | with 5 examples | 18 | 132 (84.6) | 8 (5.1) | 16 |
| Fakturownia | without it | 15 | 148 (89.7) | 2 (1.2) | 15 |
| Fakturownia | with 5 examples | 15 | 157 (95.2) | 0 (0.0) | 8 |
| Odoo | without it | 18 | 146 (81.1) | 13 (7.2) | 21 |
| Odoo | with 5 examples | 18 | 160 (88.9) | 0 (0.0) | 20 |
| Dolibarr | without it | 21 | 151 (65.4) | 52 (22.5) | 28 |
| Dolibarr | with 5 examples | 21 | 222 (96.1) | 9 (3.9) | 0 |

**v1.1: LLM-written invoices, checked by hand**

| system | invoices | fields right | invoices right | time per invoice |
|---|---|---|---|---|
| rules alone | 60 | 58.4 | 0.0 |  |
| qwen2.5:7b-instruct-q4_K_M (Ollama), asked for JSON | 60 | 92.2 | 53.3 | 1,189 ms, GPU |
| model, PyTorch | 60 | 98.0 | 85.0 |  |
| model + rules, PyTorch | 60 | 98.5 | 88.3 |  |
| model + rules, int8 in the browser | 60 | 98.5 | 86.7 | 66 ms, CPU |

**v1.1: each field, LLM-written invoices (% right)**

| field | rules alone | qwen2.5:7b-instruct-q4_K_M (Ollama), asked for JSON | model + rules, int8 in the browser |
|---|---|---|---|
| SELLER | 0.0 | 96.7 | 95.0 |
| SELLER_VAT | 94.9 | 94.9 | 100.0 |
| BUYER | 0.0 | 88.3 | 95.0 |
| BUYER_VAT | 94.9 | 81.4 | 98.3 |
| NUMBER | 0.0 | 100.0 | 100.0 |
| ISSUE_DATE | 95.0 | 96.7 | 100.0 |
| DUE_DATE | 96.7 | 96.7 | 98.3 |
| NET | 55.0 | 95.0 | 96.7 |
| VAT | 53.3 | 88.3 | 100.0 |
| TOTAL | 53.3 | 88.3 | 100.0 |
| IBAN | 100.0 | 88.3 | 100.0 |

**v1.1: invoices from the generator, a seed of their own**

| system | invoices | fields right | invoices right | time per invoice |
|---|---|---|---|---|
| rules alone | 600 | 63.1 | 0.0 |  |
| qwen2.5:7b-instruct-q4_K_M (Ollama), asked for JSON | 120 | 85.1 | 43.3 | 1,264 ms, GPU |
| model, PyTorch | 600 | 99.8 | 98.7 |  |
| model + rules, PyTorch | 600 | 99.8 | 98.7 |  |

**Browser artifacts, LLM-written invoices, model + rules (`rules.combine`)**

| export | vocabulary | int8 model | tokenizer | same spans as fp32 (int8) | fields right | invoices right | ORT CPU per invoice |
|---|---|---|---|---|---|---|---|
| v1.1 | 17,955 of 256,000 | 32.7 MB | 1.0 MB | 58 of 60 | 98.5 | 86.7 | 66 ms |
| published | 56,584 of 256,000 | 47.7 MB | 9.3 MB | 55 of 60 | 97.4 | 75.0 | 51 ms |
<!-- RESULTS:END -->

v1.2.2 shows a wrong value for 1% or less of the fields of tools it never saw and fills 60% to
87% of them; the rest it leaves empty, most often the seller and buyer of layouts that do not
name the roles.

v1.1 shows what a small tagger does with layouts. On those of the tools it was trained on (other
companies) it shows no wrong value in 411 fields and leaves 32 empty. On a layout it never saw,
the ZUGFeRD samples, 36% of the fields are right and 30% wrong, which no threshold fixes. Five
examples of that layout in training take it to 85% right and 5% wrong; left out and added back
the same way, Odoo goes from 13 wrong values to none, Dolibarr from 52 to 9 and Fakturownia from
2 to none. So the use it fits is the one a business has: train it on a few invoices of each
supplier and test it on the next ones. On LLM-written invoices, close to its training, it reads
98.5% of the fields against 92.2% for an open LLM of 7 billion parameters on a GPU.

## The data

- **Generated invoices** (`invoice-generate`): 9,000 for training, 600 each for validation and
  test, in six layout families (`layouts.py`) and six languages: companies from Faker or
  organisation patterns, VAT numbers and IBANs with valid check digits, sums that add up, and
  what invoices carry besides the fields (order numbers, BIC, line amounts, VAT per rate).
- **Composed invoices** (v1.2, `compose.py`, `invoice-generate --layouts composed`): 23,259
  more, each laid out at random from blocks (letterhead, parties side by side or stacked, labels
  beside, above or in a header row, totals, payment), with distractor dates and numbers, missing
  fields and the headings "To/From" detached from their blocks, in the six languages and the 18
  of `locale_data/`.
- **LLM-written invoices** (`invoice-llm-invoices`): a local LLM (gpt-oss-20b) designs a whole
  invoice for a given business, in its own layout and wording, and marks the field values.
  Training: 597 for 30 kinds of business, each with a layout hint; 566 pass the checks (fields
  present, identifiers as given, net + VAT = total); each is used as written and five more times
  filled with other names and numbers (`invoice-refill`), a tenth held out for validation.
  Test: 60 for 10 other kinds of business, 10 per language, without hints, every mark checked
  by hand on the rendered text (`data/test/CHECKED.md`).
- **Invoices from invoicing tools** (`scripts/realset/`), all to made-up companies; the values
  come from the tool's API after posting, or from the XML a ZUGFeRD PDF carries, and only fields
  the page prints are scored. Trained on: Dolibarr and Odoo, run locally in Docker (480
  invoices; the test set is 21 and 18 more, with other companies and seeds). Never trained on:
  Fakturownia (20 invoices from a trial account), Invoice Ninja (117 in 11 designs and 23
  languages, five designs for development, six for test), InvoiceShelf (72 in its 3 templates
  and 24 languages), InvoiceGenerator (36), three Mustang test invoices (Apache 2.0,
  `data/real/mustang/NOTICE.md`) and the official FeRD samples (kept local, their licence).
- **Labels from position.** Every generated or LLM-written invoice is printed to PDF by Chrome
  (`scripts/render.mjs`), which reports where each marked value landed; pdf.js reads the PDF
  with the widget's own code (`web/pdftext.js`) and each character takes the label of the box it
  sits in. The model is trained on exactly the text the browser gives it.
- No real invoice, company or person anywhere.

## Reproduce

Python 3.11 or 3.12, [uv](https://docs.astral.sh/uv/), Node 22 with `npm install` (Chrome and
pdf.js for rendering), an NVIDIA GPU for training (about 15 minutes on an RTX 5070 Ti) and
[Ollama](https://ollama.com) for the LLM-written invoices and the baseline.

```bash
uv sync && npm install
export PYTHONHASHSEED=0   # for invoice-generate, see below
uv run invoice-generate --per-language 1500 --seed 1 --out data/html/train.jsonl
uv run invoice-generate --per-language 100 --seed 2 --out data/html/validation.jsonl
uv run invoice-generate --per-language 100 --seed 3 --out data/html/test.jsonl
uv run invoice-llm-invoices train --per-language 100  # data/llm-train/: about 4 hours (committed)
uv run invoice-llm-invoices test --per-language 10    # data/test/: committed, checked by hand
uv run invoice-refill --fills 6
for s in train validation test llm-train llm-validation; do
  node scripts/render.mjs data/html/$s.jsonl data/text/$s.jsonl
done
node scripts/render.mjs data/test/html.jsonl data/test/text.jsonl --pdf data/test/pdf
# the tools' training invoices (data/real-train/, local) and test sets (data/real/, committed)
node scripts/realset/pdf2text.mjs data/real-train/pdf-text.jsonl data/real-train/*/*.pdf
uv run python scripts/realset/label.py --train data/real-train data/text/tools
node scripts/realset/pdf2text.mjs data/real/pdf-text.jsonl data/real/*/*.pdf
node scripts/realset/attachments.mjs data/real/zugferd-xml.jsonl data/real/ferd/*.pdf data/real/mustang/*.pdf
uv run python scripts/realset/label.py    # data/real/text.jsonl
uv run python scripts/realset/splits.py   # data/real/<tool>-test.jsonl, ninja-dev, ferd-all, configs/loto splits
uv run invoice-train --config configs/mmbert-small.yaml
uv run invoice-eval --run runs/<dir>
uv run invoice-baseline --model qwen2.5:7b-instruct-q4_K_M
uv run invoice-export --run runs/<dir> --out artifacts/mmbert-small-invoice-extraction
uv run python scripts/realset/breakdown.py artifacts/mmbert-small-invoice-extraction data/real/text.jsonl 0.65 --json results/v1.1/real-shipped.json
uv run invoice-report --run runs/<dir> --baseline runs/<baseline> --artifact artifacts/mmbert-small-invoice-extraction
```

What these commands cannot make from the repo alone:

- `invoice-generate` repeats a set only with `PYTHONHASHSEED=0`: the Italian city names Faker
  draws follow Python's string hashing, which otherwise changes with every process.
- `data/real-train/` is the 480 training invoices exported from a local Dolibarr and a local Odoo
  with `scripts/realset/dolibarr.py` and `odoo.py` (`--out data/real-train/<tool>`, other seeds
  and companies than the test set). The exports are not committed, and neither are the Docker
  setups of the four tools.
- `data/real/ferd/` is the official FeRD samples, which may not be redistributed; without them
  `ferd-all.jsonl` is empty.
- The five-example runs of the v1.1 tables (`configs/loto/`, scored by
  `scripts/realset/adaptation.py`) train on five invoices of the layout left out and test on its
  others. For Dolibarr and Odoo `splits.py` draws the five; `data/text/ferd5-train.jsonl` and
  `fakturownia5-train.jsonl` were picked by hand and are local only (`splits.py` holds the other
  invoices of the two layouts back).

v1.2 adds the composed invoices and trains on them (`L` is the 24 language codes: the first six
and those of `locale_data/`):

```bash
uv run invoice-generate --per-language 2000 --seed 4 --out data/html/composed.jsonl --layouts composed
uv run invoice-generate --per-language 100 --seed 5 --out data/html/composed-validation.jsonl --layouts composed
uv run invoice-generate --per-language 500 --seed 6 --out data/html/composed24.jsonl --layouts composed --languages $L
uv run invoice-generate --per-language 50 --seed 7 --out data/html/composed24-validation.jsonl --layouts composed --languages $L
for s in composed composed-validation composed24 composed24-validation; do
  node scripts/render.mjs data/html/$s.jsonl data/text/$s.jsonl
done
uv run invoice-train --config configs/v1.2/composed24.yaml
uv run invoice-eval --run runs/<dir> --tune data/real/ninja-dev.jsonl --tune data/real/ferd-all.jsonl
uv run invoice-export --run runs/<dir> --out artifacts/mmbert-small-invoice-extraction
uv run invoice-report --published artifacts/mmbert-small-invoice-extraction
uv run --with InvoiceGenerator python scripts/realset/igen.py   # the fresh test set, then pdf2text, label.py and splits.py as above
uv run python scripts/realset/score.py artifacts/mmbert-small-invoice-extraction 0.6 data/real/*-test.jsonl
```

The composed sets the published model was trained on came from an earlier revision of
`compose.py`: the same seeds now draw different invoices of the same kind, so a retrained model
will not match the published weights number for number.

`scripts/check_test.py` shows each test invoice as it was checked. Two parity checks run the
widget's code in Node: `web/model.js` on the export, compared with Python span by span (run for
v1.1: `results/v1.1/js-parity.txt`), and `web/review.js` against `review.py` on every invoice of
the tools' sets, with the model's own spans and confidences (run for v1.2.1:
`results/real-parity.txt`, all 370 the same). `<dir>` and `<cases.json>` are outside the repo:

```bash
npm install --prefix <dir> @huggingface/transformers@4.3.1
node scripts/js-parity.mjs artifacts/mmbert-small-invoice-extraction <dir>
uv run python scripts/realset/parity_cases.py <cases.json> data/real/*-test.jsonl data/real/ninja-dev.jsonl data/real/ferd-all.jsonl data/test/text.jsonl
node scripts/real-parity.mjs <cases.json>
```

### Development

```bash
uv run ruff check . && uv run ruff format --check .   # lint and format
uv run mypy                                           # strict: src, tests and scripts
uv run pytest                                         # CPU, seconds
uv run invoice-train --config configs/smoke.yaml      # GPU, minutes: the pipeline end to end
node --test "web/*.test.js"                           # widget, parity with Python
npx prettier@3.3.3 --check "web/*.js"                 # widget format
npx -p typescript@5.6.3 tsc -p jsconfig.json          # widget JSDoc types
```

## Design

- **The PDF's text layer.** Invoices from accounting systems are digital PDFs; their text is
  exact, free and fast, where OCR would add a model of its own and its errors. The cost: scans
  and photos cannot be read, and the widget says so when a PDF has no text.
- **A tagger.** The model marks words in the text, so every value it gives is on the page and
  can be shown where it stands; it cannot invent a number. Tagging needs no prompt and takes a
  fraction of a second on a CPU.
- **Check digits.** A VAT number or an IBAN either passes its check digits or it does not. When
  the model's pick fails them, or the model found none, the first number that passes takes its
  place (`review.py`, `web/review.js`). Rules alone cannot name a company or tell an invoice
  number from an order number: 58% of the fields, no invoice whole.
- **Reading order.** Where seller and buyer stand side by side, reading the page line by line
  interleaves them ("Seller: / Buyer: / Mills Ltd / Greenwood Housing"). `web/pdftext.js` cuts
  the page into blocks first (a simplified XY-cut): across at wide empty bands, then side by side
  where both sides are running text. Tables are not cut, so a label keeps its value on its line.
- **One field per run of characters.** A value never changes field without whitespace, so the
  decoder gives "INV-2026-057" or "2026-11-07" one field from its first tagged piece to its last
  letter or digit (`one_field_per_run`, `oneFieldPerRun`).
- **LLM-written training invoices.** A model trained on the generator alone learns the
  generator's layouts and reads invoices written another way much worse. The LLM-written
  invoices teach it layouts nobody planned; they are filled again with new names so that the
  LLM's favourite companies are not learnt.
- **Who is the seller.** Many layouts print two company blocks without saying which is which,
  and on a layout it never saw the model's guess by position is often wrong. The page decides
  (`roles_check`): a heading before a name ("Nabywca:", "Bill to,", "Rechnungsanschrift"), or a
  row of headings over the blocks in their order, in every language (`roles.json`). Without one,
  the widget lists both companies with their VAT numbers, roles not named.
- **Whose VAT number.** The company named above a number is a guess where two blocks stand side
  by side. The page says more (`_vat_owners`): a role word on the number's own line ("USt-IdNr.
  Kunde:"), a number alone in the footer (the seller's). Two numbers with no company name
  between them, one of them read: not shown.
- **Amounts.** Net + VAT = total, so two of them find the third on the page, and a net that
  does not fit (a line's amount) gives way to the pair that adds up to the total
  (`_complete_amounts`); two that fit nothing are not shown. A net or a total read alone finds
  the other two when exactly one pair printed with cents adds up with it.
- **The vocabulary of the export.** The export keeps the embedding rows of the training texts,
  of 4,000 made-up names and addresses per language and of the first 32,768 ids (56,584 of
  256,000 rows, 47.7 MB) and maps other ids to UNK inside the graph; the full vocabulary is 125
  MB. The tokenizer keeps the first 160,000 ids (9.3 MB), so that a rarer word reaches the model
  as UNK, as with the full tokenizer, and is not split into other pieces, which read names worse
  on the development sets.

## Widget releases

The widget is `web/`, vendored by the website from a tag; the model on the Hub stays v1.2.0.

- v1.2.5: the widget's styles ship with it (`web/invoice-widget.css`).
- v1.2.4: "✓ check digits" appears only where a check-digit algorithm verified the value, also
  for a VAT number or an IBAN printed without its country prefix. A value shown because its shape
  fits a rule with no check digit (every Spanish, Slovenian and Latvian number, some Czech and
  Bulgarian ones) carries no mark.
- v1.2.3: one VAT number read for both listed companies is shown for neither.
- v1.2.2: a net or a total read alone finds the other two amounts on the page.
- v1.2.1: the page says who the buyer is, whose a VAT number is and which amounts add up.

## Limitations

- Digital PDFs only: no scans, no photos.
- One-page invoices of small businesses. Long invoices with many pages and hundreds of lines
  have not been measured. No real invoice has been scored yet: the tools' PDFs carry made-up
  companies.
- Seller and buyer need a heading on the page. Without one they are listed as the companies on
  the invoice, and about 8% of the names listed are wrong (a name cut short, an address).
- Amounts whose net and VAT do not add up to the printed total are not shown.
- Text in decomposed Unicode (a letter and its accent as two characters) can be read differently
  by the widget and by `review.py` where a row of headings names seller and buyer: the two count
  the words of such a row differently.
- The ZUGFeRD samples, a layout far from the others, still show 5% wrong values.
- The French VAT check tests the key, not the SIREN's Luhn digit; Spanish, Slovenian and Latvian
  numbers are checked for shape only.
- Two LLM-written test invoices call themselves by words that are not Lithuanian for an invoice;
  the document check rejects them.
- Company names are the weakest fields: a name cut short or without its legal form.

## Licence

Code: Apache-2.0. Base model: [jhu-clsp/mmBERT-small](https://huggingface.co/jhu-clsp/mmBERT-small)
(MIT). Every invoice in `data/` is made up.
