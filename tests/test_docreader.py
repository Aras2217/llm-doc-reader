"""Offline tests: the Claude client is replaced by a fake, so no API key or network is needed."""
import csv
import json
from types import SimpleNamespace

import pytest

from pydantic import ValidationError

from docreader import (ExtractionError, Invoice, LineItem, Receipt, ReceiptItem, check_invoice, check_receipt,
                       extract_document, extract_invoice)
from docreader.cli import RECEIPT_CSV_FIELDS, run
from docreader.extract import content_block


def make_invoice(**over) -> Invoice:
    data = dict(
        vendor_name="Northwind Office Supplies Ltd.", invoice_number="NW-1", invoice_date="2026-11-03",
        currency="EUR", line_items=[LineItem(description="Paper", quantity=4, unit_price=24.5, amount=98.0),
                                    LineItem(description="Toner", quantity=2, unit_price=61.9, amount=123.8)],
        subtotal=221.8, tax_total=44.36, total=266.16,
    )
    data.update(over)
    return Invoice(**data)


def make_receipt(**over) -> Receipt:
    data = dict(
        merchant_name="Corner Cafe", date="2026-12-01", time="08:45", currency="USD",
        items=[ReceiptItem(description="Latte", quantity=2, unit_price=4.5, amount=9.0),
               ReceiptItem(description="Croissant", quantity=1, unit_price=3.25, amount=3.25)],
        subtotal=12.25, tax_total=1.0, total=13.25, payment_method="card",
    )
    data.update(over)
    return Receipt(**data)


class FakeMessages:
    def __init__(self, invoice=None, stop_reason="end_turn"):
        self.invoice, self.stop_reason, self.calls = invoice, stop_reason, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            parsed_output=self.invoice, stop_reason=self.stop_reason, model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=1500, output_tokens=200),
        )


def fake_client(**kw):
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(**kw)))


# --- checks -------------------------------------------------------------

def test_consistent_invoice_has_no_warnings():
    assert check_invoice(make_invoice()) == []


def test_wrong_line_amount_is_flagged():
    inv = make_invoice(line_items=[LineItem(description="Paper", quantity=4, unit_price=24.5, amount=89.0)],
                       subtotal=89.0, tax_total=17.8, total=106.8)
    w = check_invoice(inv)
    assert len(w) == 1 and w[0].startswith("line 1: 4.0 x 24.5 = 98.00")


def test_subtotal_and_total_mismatch_are_flagged():
    w = check_invoice(make_invoice(subtotal=200.0, total=300.0))
    assert any("line items sum to 221.80" in x for x in w)
    assert any("but total is 300.00" in x for x in w)


def test_rounding_within_tolerance_is_accepted():
    assert check_invoice(make_invoice(total=266.17)) == []


# --- receipts: schema and checks ---------------------------------------

def test_receipt_optional_fields_default_to_none():
    r = Receipt(merchant_name="Kiosk", date="2026-12-01", currency="EUR",
                items=[ReceiptItem(description="Water", quantity=1, unit_price=1.5, amount=1.5)],
                tax_total=0, total=1.5)
    assert r.merchant_tax_id is None and r.time is None and r.subtotal is None and r.payment_method is None


def test_receipt_payment_method_is_restricted():
    with pytest.raises(ValidationError):
        make_receipt(payment_method="bitcoin")


def test_consistent_receipt_has_no_warnings():
    assert check_receipt(make_receipt()) == []


def test_receipt_wrong_line_amount_is_flagged():
    w = check_receipt(make_receipt(items=[ReceiptItem(description="Latte", quantity=2, unit_price=4.5, amount=8.0)],
                                   subtotal=8.0, total=9.0))
    assert len(w) == 1 and w[0].startswith("line 1: 2.0 x 4.5 = 9.00")


def test_receipt_subtotal_and_total_mismatch_are_flagged():
    w = check_receipt(make_receipt(subtotal=10.0, total=20.0))
    assert any("line items sum to 12.25" in x for x in w)
    assert any("but total is 20.00" in x for x in w)


def test_receipt_without_subtotal_accepts_tax_inclusive_total():
    # items 12.25, tax 1.00 already included in prices
    assert check_receipt(make_receipt(subtotal=None, total=12.25)) == []


def test_receipt_without_subtotal_accepts_tax_added_total():
    # items 12.25 + tax 1.00
    assert check_receipt(make_receipt(subtotal=None, total=13.25)) == []


def test_receipt_without_subtotal_flags_total_mismatch():
    w = check_receipt(make_receipt(subtotal=None, total=20.0))
    assert w == ["items sum to 12.25 (13.25 with tax 1.00), but total is 20.00"]


def test_receipt_without_items_is_flagged():
    w = check_receipt(make_receipt(items=[], subtotal=None))
    assert w == ["no items found"]


# --- content blocks -----------------------------------------------------

def test_pdf_becomes_document_block(tmp_path):
    f = tmp_path / "a.PDF"
    f.write_bytes(b"%PDF-1.4 test")
    b = content_block(f)
    assert b["type"] == "document" and b["source"]["media_type"] == "application/pdf"
    assert "\n" not in b["source"]["data"]


def test_jpg_becomes_image_block(tmp_path):
    f = tmp_path / "scan.jpg"
    f.write_bytes(b"\xff\xd8\xff")
    assert content_block(f)["source"]["media_type"] == "image/jpeg"


def test_unsupported_type_raises(tmp_path):
    f = tmp_path / "a.docx"
    f.write_bytes(b"x")
    with pytest.raises(ExtractionError):
        content_block(f)


# --- extraction ---------------------------------------------------------

def test_extract_sends_schema_document_and_fallback(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    client = fake_client(invoice=make_invoice())
    r = extract_invoice(f, client=client, model="claude-opus-5-5")
    call = client.beta.messages.calls[0]
    assert call["output_format"] is Invoice
    assert call["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in call["betas"]
    assert call["messages"][0]["content"][0]["type"] == "document"
    assert r.invoice.total == 266.16 and r.warnings == [] and r.input_tokens == 1500


def test_refusal_raises(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    with pytest.raises(ExtractionError, match="declined"):
        extract_invoice(f, client=fake_client(invoice=None, stop_reason="refusal"))


def test_truncated_output_raises(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    with pytest.raises(ExtractionError, match="cut off"):
        extract_invoice(f, client=fake_client(invoice=None, stop_reason="max_tokens"))


def test_extract_receipt_uses_receipt_schema_prompt_and_checks(tmp_path):
    f = tmp_path / "r.jpg"
    f.write_bytes(b"\xff\xd8\xff")
    client = fake_client(invoice=make_receipt(total=99.0))
    r = extract_document(f, doc_type="receipt", client=client)
    call = client.beta.messages.calls[0]
    assert call["output_format"] is Receipt
    assert "receipt" in call["messages"][0]["content"][1]["text"]
    assert r.doc_type == "receipt" and r.document.total == 99.0
    assert any("but total is 99.00" in x for x in r.warnings)


def test_extract_document_defaults_to_invoice(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    client = fake_client(invoice=make_invoice())
    r = extract_document(f, client=client)
    assert client.beta.messages.calls[0]["output_format"] is Invoice
    assert r.doc_type == "invoice" and r.invoice is r.document


def test_unknown_doc_type_raises(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    with pytest.raises(ValueError, match="doc_type"):
        extract_document(f, doc_type="passport", client=fake_client())


# --- CLI ----------------------------------------------------------------

def test_cli_writes_json_and_csv_and_reports_bad_files(tmp_path, capsys):
    src = tmp_path / "in"
    src.mkdir()
    (src / "good.pdf").write_bytes(b"%PDF-1.4")
    (src / "notes.txt").write_text("ignored: not a supported type")
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"x")
    out = tmp_path / "out"
    code = run([str(src), str(bad)], str(out), "claude-opus-5-5", "low",
               client=fake_client(invoice=make_invoice(total=999.0)))
    assert code == 1  # one file failed
    saved = json.loads((out / "good.json").read_text())
    assert saved["invoice"]["invoice_number"] == "NW-1"
    assert saved["warnings"] and "but total is 999.00" in saved["warnings"][0]
    rows = list(csv.DictReader(open(out / "summary.csv")))
    assert [r["file"] for r in rows] == ["good.pdf", "bad.docx"]
    assert rows[1]["error"].startswith("unsupported file type")
    assert "1/2 extracted" in capsys.readouterr().out


def test_cli_empty_input_returns_2(tmp_path):
    assert run([str(tmp_path)], str(tmp_path / "out"), "m", "low", client=fake_client()) == 2


def test_cli_receipt_mode_writes_receipt_json_and_csv(tmp_path, capsys):
    src = tmp_path / "in"
    src.mkdir()
    (src / "coffee.jpg").write_bytes(b"\xff\xd8\xff")
    out = tmp_path / "out"
    code = run([str(src)], str(out), "claude-opus-5-5", "low",
               client=fake_client(invoice=make_receipt()), doc_type="receipt")
    assert code == 0
    saved = json.loads((out / "coffee.json").read_text())
    assert saved["receipt"]["merchant_name"] == "Corner Cafe" and saved["warnings"] == []
    reader = csv.DictReader(open(out / "summary.csv"))
    assert reader.fieldnames == RECEIPT_CSV_FIELDS
    row = next(reader)
    assert row["merchant_name"] == "Corner Cafe" and row["payment_method"] == "card" and row["items"] == "2"
    assert "Corner Cafe" in capsys.readouterr().out


def test_cli_type_flag_is_parsed(monkeypatch):
    seen = {}
    monkeypatch.setattr("docreader.cli.run", lambda *a, **kw: seen.update(kw) or 0)
    from docreader.cli import main
    assert main(["x.pdf", "--type", "receipt"]) == 0 and seen["doc_type"] == "receipt"
    with pytest.raises(SystemExit):
        main(["x.pdf", "--type", "passport"])


def test_cli_unknown_doc_type_raises_before_any_file(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    (src / "a.pdf").write_bytes(b"%PDF-1.4")
    out = tmp_path / "out"
    client = fake_client(invoice=make_invoice())
    with pytest.raises(ValueError, match="doc_type"):
        run([str(src)], str(out), "m", "low", client=client, doc_type="passport")
    assert client.beta.messages.calls == [] and not out.exists()
