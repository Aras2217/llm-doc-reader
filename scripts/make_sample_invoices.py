"""Generate fictional sample invoices (PDF) for trying the tool. All companies are made up.

Usage: python scripts/make_sample_invoices.py --out samples
"""
import argparse
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SAMPLES = [
    {
        "file": "northwind_2026-0141.pdf",
        "vendor": "Northwind Office Supplies Ltd.", "tax_id": "GB 123 4567 89",
        "customer": "Bluefield Analytics GmbH", "number": "NW-2026-0141",
        "date": "2026-11-03", "due": "2026-12-03", "currency": "EUR", "tax_rate": 0.20,
        "lines": [("A4 paper, 80g (box of 5 reams)", 4, 24.50), ("Toner cartridge TN-2420", 2, 61.90),
                  ("Desk organiser, bamboo", 3, 18.00)],
    },
    {
        "file": "harbor_logistics_88213.pdf",
        "vendor": "Harbor Freight Logistics Inc.", "tax_id": None,
        "customer": "Kestrel Outdoor Co.", "number": "88213",
        "date": "2026-10-17", "due": None, "currency": "USD", "tax_rate": 0.0,
        "lines": [("Pallet shipping LAX to SEA", 2, 340.00), ("Liftgate service", 1, 75.00)],
    },
]


def draw(sample: dict, out: Path) -> None:
    c = canvas.Canvas(str(out / sample["file"]), pagesize=A4)
    w, h = A4
    y = h - 60
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, sample["vendor"])
    c.setFont("Helvetica", 10)
    if sample["tax_id"]:
        c.drawString(50, y - 16, f"VAT No: {sample['tax_id']}")
    c.setFont("Helvetica-Bold", 20)
    c.drawRightString(w - 50, y, "INVOICE")
    c.setFont("Helvetica", 10)
    meta = [("Invoice #", sample["number"]), ("Date", sample["date"])]
    if sample["due"]:
        meta.append(("Due", sample["due"]))
    for i, (k, v) in enumerate(meta):
        c.drawRightString(w - 50, y - 20 - i * 14, f"{k}: {v}")
    c.drawString(50, y - 60, "Bill to:")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y - 74, sample["customer"])

    y -= 120
    c.setFont("Helvetica-Bold", 10)
    for x, t in [(50, "Description"), (330, "Qty"), (400, "Unit price"), (w - 50, "Amount")]:
        (c.drawRightString if x == w - 50 else c.drawString)(x, y, t)
    c.line(50, y - 5, w - 50, y - 5)
    c.setFont("Helvetica", 10)
    subtotal = 0.0
    for desc, qty, price in sample["lines"]:
        y -= 20
        amount = round(qty * price, 2)
        subtotal += amount
        c.drawString(50, y, desc)
        c.drawString(330, y, str(qty))
        c.drawString(400, y, f"{price:,.2f}")
        c.drawRightString(w - 50, y, f"{amount:,.2f}")
    tax = round(subtotal * sample["tax_rate"], 2)
    y -= 35
    cur = sample["currency"]
    rows = [("Subtotal", subtotal)]
    if sample["tax_rate"]:
        rows.append((f"VAT {int(sample['tax_rate'] * 100)}%", tax))
    rows.append((f"Total ({cur})", subtotal + tax))
    for k, v in rows:
        c.drawRightString(w - 150, y, k)
        c.drawRightString(w - 50, y, f"{v:,.2f}")
        y -= 16
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(50, 50, "Fictional sample invoice generated for testing llm-doc-reader.")
    c.save()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="samples")
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for s in SAMPLES:
        draw(s, out)
        print("wrote", out / s["file"])
