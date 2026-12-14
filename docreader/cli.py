"""docreader: turn invoice PDFs/images into JSON files and one summary CSV.

Usage:
  docreader invoices/ --out out/            # every PDF/image in a folder
  docreader a.pdf b.png --out out/ --model claude-haiku-5-5
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import anthropic

from .extract import DEFAULT_MODEL, IMAGE_TYPES, ExtractionError, Result, extract_invoice

SUPPORTED = {".pdf", *IMAGE_TYPES}
CSV_FIELDS = ["file", "vendor_name", "invoice_number", "invoice_date", "currency",
              "subtotal", "tax_total", "total", "line_items", "warnings", "error"]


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
    inv = result.invoice
    return {
        "file": path.name, "vendor_name": inv.vendor_name, "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date, "currency": inv.currency, "subtotal": inv.subtotal,
        "tax_total": inv.tax_total, "total": inv.total, "line_items": len(inv.line_items),
        "warnings": " | ".join(result.warnings), "error": "",
    }


def run(inputs: list[str], out_dir: str, model: str, effort: str, client=None) -> int:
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
            r = extract_invoice(f, client=client, model=model, effort=effort)
        except (ExtractionError, anthropic.APIError, OSError) as e:
            failed += 1
            print(f"FAIL  {f.name}: {e}", file=sys.stderr)
            rows.append(csv_row(f, None, str(e)))
            continue
        (out / f"{f.stem}.json").write_text(
            json.dumps({"invoice": r.invoice.model_dump(), "warnings": r.warnings,
                        "model": r.model, "usage": {"input": r.input_tokens, "output": r.output_tokens}},
                       indent=2, ensure_ascii=False)
        )
        flag = "WARN" if r.warnings else "OK  "
        print(f"{flag}  {f.name}: {r.invoice.vendor_name} #{r.invoice.invoice_number} "
              f"{r.invoice.total:.2f} {r.invoice.currency}")
        for w in r.warnings:
            print(f"        - {w}")
        rows.append(csv_row(f, r))
    with open(out / "summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\n{len(files) - failed}/{len(files)} extracted -> {out}/summary.csv")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="docreader", description="Extract invoices to JSON + CSV with Claude.")
    ap.add_argument("inputs", nargs="+", help="PDF/image files or folders")
    ap.add_argument("--out", default="out", help="output folder (default: out/)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    args = ap.parse_args(argv)
    return run(args.inputs, args.out, args.model, args.effort)


if __name__ == "__main__":
    sys.exit(main())
