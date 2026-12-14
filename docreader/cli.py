"""docreader: turn invoice or receipt PDFs/images into JSON files and one summary CSV.

Usage:
  docreader invoices/ --out out/            # every PDF/image in a folder
  docreader a.pdf b.png --out out/ --model claude-haiku-5-5
  docreader receipts/ --out out/ --type receipt
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import anthropic

from .extract import DEFAULT_MODEL, DOC_TYPES, IMAGE_TYPES, ExtractionError, Result, extract_document

SUPPORTED = {".pdf", *IMAGE_TYPES}
CSV_FIELDS = ["file", "vendor_name", "invoice_number", "invoice_date", "currency",
              "subtotal", "tax_total", "total", "line_items", "warnings", "error"]
RECEIPT_CSV_FIELDS = ["file", "merchant_name", "merchant_tax_id", "date", "time", "currency", "subtotal",
                      "tax_total", "total", "payment_method", "items", "warnings", "error"]


def collect(inputs: list[str]) -> list[Path]:
    files = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in SUPPORTED)
        else:
            files.append(p)
    return files


def csv_row(path: Path, result: Result | None, error: str = "") -> dict:
    if result is None:
        return {"file": path.name, "error": error}
    if result.doc_type == "receipt":
        rec = result.document
        return {
            "file": path.name, "merchant_name": rec.merchant_name, "merchant_tax_id": rec.merchant_tax_id,
            "date": rec.date, "time": rec.time, "currency": rec.currency, "subtotal": rec.subtotal,
            "tax_total": rec.tax_total, "total": rec.total, "payment_method": rec.payment_method,
            "items": len(rec.items), "warnings": " | ".join(result.warnings), "error": "",
        }
    inv = result.document
    return {
        "file": path.name, "vendor_name": inv.vendor_name, "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date, "currency": inv.currency, "subtotal": inv.subtotal,
        "tax_total": inv.tax_total, "total": inv.total, "line_items": len(inv.line_items),
        "warnings": " | ".join(result.warnings), "error": "",
    }


def summary_line(result: Result) -> str:
    d = result.document
    if result.doc_type == "receipt":
        return f"{d.merchant_name} {d.date} {d.total:.2f} {d.currency}"
    return f"{d.vendor_name} #{d.invoice_number} {d.total:.2f} {d.currency}"


def run(inputs: list[str], out_dir: str, model: str, effort: str, client=None, doc_type: str = "invoice") -> int:
    if doc_type not in DOC_TYPES:
        raise ValueError(f"unknown doc_type {doc_type!r} (use one of: {', '.join(DOC_TYPES)})")
    files = collect(inputs)
    if not files:
        print("no PDF or image files found", file=sys.stderr)
        return 2
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    client = client or anthropic.Anthropic()
    rows, failed = [], 0
    for f in files:
        try:
            r = extract_document(f, doc_type=doc_type, client=client, model=model, effort=effort)
        except (ExtractionError, anthropic.APIError, OSError) as e:
            failed += 1
            print(f"FAIL  {f.name}: {e}", file=sys.stderr)
            rows.append(csv_row(f, None, str(e)))
            continue
        (out / f"{f.stem}.json").write_text(
            json.dumps({doc_type: r.document.model_dump(), "warnings": r.warnings,
                        "model": r.model, "usage": {"input": r.input_tokens, "output": r.output_tokens}},
                       indent=2, ensure_ascii=False)
        )
        flag = "WARN" if r.warnings else "OK  "
        print(f"{flag}  {f.name}: {summary_line(r)}")
        for w in r.warnings:
            print(f"        - {w}")
        rows.append(csv_row(f, r))
    with open(out / "summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=RECEIPT_CSV_FIELDS if doc_type == "receipt" else CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\n{len(files) - failed}/{len(files)} extracted -> {out}/summary.csv")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="docreader", description="Extract invoices or receipts to JSON + CSV with Claude.")
    ap.add_argument("inputs", nargs="+", help="PDF/image files or folders")
    ap.add_argument("--out", default="out", help="output folder (default: out/)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    ap.add_argument("--type", dest="doc_type", default="invoice", choices=list(DOC_TYPES),
                    help="document type (default: invoice)")
    args = ap.parse_args(argv)
    return run(args.inputs, args.out, args.model, args.effort, doc_type=args.doc_type)


if __name__ == "__main__":
    sys.exit(main())
