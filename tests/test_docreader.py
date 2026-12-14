"""Offline tests: the Claude client is replaced by a fake, so no API key or network is needed."""
import csv
import json
from types import SimpleNamespace

import pytest

from docreader import ExtractionError, Invoice, LineItem, check_invoice, extract_invoice
from docreader.cli import run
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
