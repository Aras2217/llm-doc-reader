# llm-doc-reader

Turn invoice and receipt PDFs and photos into **validated, structured data** with Claude: one JSON file per document plus a `summary.csv` you can open in Excel or import into your accounting tool.

[![tests](https://github.com/Aras2217/llm-doc-reader/actions/workflows/tests.yml/badge.svg)](https://github.com/Aras2217/llm-doc-reader/actions/workflows/tests.yml)
![license](https://img.shields.io/badge/license-MIT-green)

```
$ docreader samples/ --out out/
OK    harbor_logistics_88213.pdf: Harbor Freight Logistics Inc. #88213 755.00 USD
OK    northwind_2026-0141.pdf: Northwind Office Supplies Ltd. #NW-2026-0141 330.96 EUR

2/2 extracted -> out/summary.csv
```
*(Expected output for the fictional invoices in `samples/`; the values come from those PDFs.)*

## What makes it more than "ask the LLM for JSON"

- **Schema-guaranteed output.** Uses Claude's structured outputs with a Pydantic model (`docreader/schema.py`), so every response parses into the same `Invoice` shape: vendor, tax id, dates, currency, line items, subtotal, tax, total.
- **The numbers are checked, not trusted.** Every extraction is verified: `qty × unit price = line amount`, lines sum to the subtotal, `subtotal + tax = total`. Anything that doesn't add up is flagged as a warning in the JSON and the CSV, so a human only looks at the invoices that need it.
- **PDFs and images** (PNG, JPG, WEBP, GIF): scanned paper invoices and phone photos work too, because the document goes to the model as-is, no OCR step.
- **Batch friendly.** Point it at a folder; one failed file never stops the run, and failures are listed in the CSV with the reason.
- **Production details handled:** refusal and truncated-output detection, server-side model fallback, token usage recorded per document, typed API errors.
- **Fully tested offline.** The test suite fakes the API client, so it runs in CI with no key and no cost.

## Install

```bash
git clone https://github.com/Aras2217/llm-doc-reader && cd llm-doc-reader
pip install -e ".[dev]"
export ANTHROPIC_API_KEY=...        # https://console.anthropic.com
```

## Use

```bash
python scripts/make_sample_invoices.py --out samples   # two fictional invoices to try
docreader samples/ --out out/
docreader scan.jpg invoice.pdf --out out/ --model claude-haiku-5-5   # cheaper model for high volume
```

Output per invoice (`out/<name>.json`):

```json
{
  "invoice": {
    "vendor_name": "Northwind Office Supplies Ltd.",
    "vendor_tax_id": "GB 123 4567 89",
    "customer_name": "Bluefield Analytics GmbH",
    "invoice_number": "NW-2026-0141",
    "invoice_date": "2026-11-03",
    "due_date": "2026-12-03",
    "currency": "EUR",
    "line_items": [
      {"description": "A4 paper, 80g (box of 5 reams)", "quantity": 4, "unit_price": 24.5, "amount": 98.0},
      {"description": "Toner cartridge TN-2420", "quantity": 2, "unit_price": 61.9, "amount": 123.8},
      {"description": "Desk organiser, bamboo", "quantity": 3, "unit_price": 18.0, "amount": 54.0}
    ],
    "subtotal": 275.8,
    "tax_total": 55.16,
    "total": 330.96
  },
  "warnings": [],
  "model": "claude-opus-5-5",
  "usage": {"input": "<tokens>", "output": "<tokens>"}
}
```

<img src="docs/sample_invoice.png" width="420" alt="fictional sample invoice">

## Use it as a library

```python
from docreader import extract_invoice

r = extract_invoice("invoice.pdf")
print(r.invoice.total, r.invoice.currency, r.warnings)
```

## Receipts

Pass `--type receipt` to extract till receipts instead of invoices:

```bash
docreader receipts/ --out out/ --type receipt
```

Each receipt is saved as a `Receipt` with these fields: merchant, tax id, date, time, currency, items, subtotal, tax, total and payment method (cash/card/other). The same arithmetic checks run on receipts. Many receipts don't print a pre-tax subtotal. When it's missing, the total is still checked: it must equal the items either on their own (prices already include tax) or plus tax. Each JSON file stores the data under a `"receipt"` key instead of `"invoice"`, and `summary.csv` uses receipt columns. From Python: `extract_document("receipt.jpg", doc_type="receipt")`.

## Adapting it

The schemas live in one Pydantic file. To add another document type (purchase orders, delivery notes, bank statements, customs forms), add a model in `schema.py`, a check function in `checks.py`, and a prompt plus a `DOC_TYPES` entry in `extract.py`. In `cli.py`, add its CSV columns and summary line. Receipts were added this way.

## Tests

```bash
pytest -q
```

## Need something like this?

I build document automation and AI integrations: invoice and receipt intake into accounting tools, email-to-ERP pipelines, internal dashboards. Reach me through my GitHub profile.

## License

MIT
