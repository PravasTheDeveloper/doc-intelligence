from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas

from app import pipeline
from app.auth import seed_demo_user
from app.db import init_db
from app.main import app
from app.parser import DocumentParseError, extract_document_text
from app.splitter import split_into_invoices


def _batch_pdf(invoices: list[tuple[str, str, int]]) -> bytes:
    """One PDF holding several invoices. Each tuple: (invoice number, total, page count).

    Continuation pages carry no invoice number, like real multi-page invoices.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for number, total, pages in invoices:
        subtotal = f"{float(total) / 1.1:.2f}"
        tax = f"{float(total) - float(subtotal):.2f}"
        for page in range(pages):
            y = 780
            if page == 0:
                for line in (
                    f"Supplier {number[-1]} Medical Ltd",
                    f"Invoice No: {number}",
                    "Invoice Date: 2026-11-20",
                    "Bill To: Care Guide Clinic",
                ):
                    c.drawString(72, y, line)
                    y -= 20
            else:
                c.drawString(72, y, "Terms: payment due within 30 days. (continued)")
                y -= 20
            if page == pages - 1:
                for line in (
                    f"Subtotal: {subtotal} USD",
                    f"Tax: {tax} USD",
                    f"Total: {total} USD",
                ):
                    c.drawString(72, y, line)
                    y -= 20
            c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "big.db"
    monkeypatch.setenv("DOC_INTEL_DB_PATH", str(db_path))
    monkeypatch.setenv("DOC_INTEL_STORAGE_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", "test-secret-long-enough")
    init_db(db_path)
    seed_demo_user()
    with TestClient(app) as c:
        token = c.post(
            "/api/auth/login",
            json={"email": "demo@docintelligence.com", "password": "demo12345"},
        ).json()["token"]
        yield c, {"Authorization": f"Bearer {token}"}


def test_splitter_groups_continuation_pages_and_detects_boundaries() -> None:
    pages = [
        "Cover sheet for batch",          # no number: joins the first invoice
        "Invoice No: A-1\nTotal: 10",
        "continued...",
        "Invoice Number: B-2\nTotal: 20",
        "Invoice No: B-2 (page 2)",       # same number repeated: same invoice
        "INVOICE # C-3",
    ]
    segments = split_into_invoices(pages)
    assert [(s.invoice_number, s.page_range) for s in segments] == [
        ("A-1", "1-3"),
        ("B-2", "4-5"),
        ("C-3", "6"),
    ]
    assert split_into_invoices(["no numbers", "anywhere"])[0].page_range == "1-2"


def test_pdf_page_range_reads_only_those_pages(tmp_path: Path) -> None:
    path = tmp_path / "batch.pdf"
    path.write_bytes(_batch_pdf([("INV-A1", "110.00", 1), ("INV-B2", "220.00", 2)]))
    parsed = extract_document_text(path, "PDF", page_range="2-3")
    assert "INV-B2" in parsed.raw_text and "INV-A1" not in parsed.raw_text
    assert parsed.unit_count == 2 and len(parsed.pages) == 2
    with pytest.raises(DocumentParseError):
        extract_document_text(path, "PDF", page_range="2-9")


def test_multi_invoice_pdf_is_split_into_separate_invoices(client) -> None:
    c, headers = client
    pdf = _batch_pdf([("INV-A1", "110.00", 2), ("INV-B2", "220.00", 1), ("INV-C3", "330.00", 3)])
    parent_id = c.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("batch.pdf", pdf, "application/pdf"))],
    ).json()[0]["id"]

    parent = c.get(f"/api/documents/{parent_id}", headers=headers).json()
    assert parent["status"] == "DONE"
    assert parent["needs_review"] is False
    children = parent["children"]
    assert [(ch["invoice_number"], ch["page_range"], ch["total"]) for ch in children] == [
        ("INV-A1", "1-2", 110.0),
        ("INV-B2", "3", 220.0),
        ("INV-C3", "4-6", 330.0),
    ]
    assert all(ch["parent_id"] == parent_id and ch["status"] == "DONE" for ch in children)
    assert children[0]["filename"] == "batch.pdf [pages 1-2]"

    child = c.get(f"/api/documents/{children[2]['id']}", headers=headers).json()
    assert child["extracted_fields"]["invoice_number"] == "INV-C3"
    assert "INV-A1" not in child["raw_text"]  # each invoice only sees its own pages
    assert "Split into 3 invoices" in parent["processing_history"][-1]["message"]

    # Children are normal documents: listed, searchable, correctable.
    listed = {d["id"] for d in c.get("/api/documents", headers=headers).json()}
    assert {parent_id, *[ch["id"] for ch in children]} <= listed
    hits = c.get("/api/documents/search?q=INV-B2", headers=headers).json()
    assert children[1]["id"] in [h["id"] for h in hits]


def test_extraction_crash_marks_document_failed_not_stuck(client, monkeypatch) -> None:
    c, headers = client

    real = pipeline.extract_invoice_fields

    def boom(*_args, **_kwargs):
        raise RuntimeError("model exploded")

    monkeypatch.setattr(pipeline, "extract_invoice_fields", boom)
    pdf = _batch_pdf([("INV-Z9", "99.00", 1)])
    doc_id = c.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("one.pdf", pdf, "application/pdf"))],
    ).json()[0]["id"]

    detail = c.get(f"/api/documents/{doc_id}", headers=headers).json()
    assert detail["status"] == "FAILED"
    assert detail["needs_review"] is True
    assert "model exploded" in detail["validation_errors"][0]["message"]

    # After the cause is gone, Reprocess recovers the document.
    monkeypatch.setattr(pipeline, "extract_invoice_fields", real)
    assert c.post(f"/api/documents/{doc_id}/reprocess", headers=headers).status_code == 200
    assert c.get(f"/api/documents/{doc_id}", headers=headers).json()["status"] == "DONE"


def test_one_failing_invoice_in_a_batch_does_not_fail_the_others(client, monkeypatch) -> None:
    c, headers = client
    real = pipeline.extract_invoice_fields

    def flaky(raw_text: str, used_ocr: bool = False):
        if "INV-B2" in raw_text:
            raise RuntimeError("bad page")
        return real(raw_text, used_ocr=used_ocr)

    monkeypatch.setattr(pipeline, "extract_invoice_fields", flaky)
    pdf = _batch_pdf([("INV-A1", "110.00", 1), ("INV-B2", "220.00", 1), ("INV-C3", "330.00", 1)])
    parent_id = c.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("batch.pdf", pdf, "application/pdf"))],
    ).json()[0]["id"]
    parent = c.get(f"/api/documents/{parent_id}", headers=headers).json()
    assert [ch["status"] for ch in parent["children"]] == ["DONE", "FAILED", "DONE"]
    assert parent["status"] == "DONE" and parent["needs_review"] is True


def test_multipage_tiff_ocr(tmp_path: Path) -> None:
    frames = []
    for text in ("INVOICE NO: TIF-501", "TOTAL: 845.25 USD"):
        img = Image.new("RGB", (900, 260), "white")
        ImageDraw.Draw(img).text((40, 90), text, fill="black", font=ImageFont.load_default(size=34))
        frames.append(img)
    path = tmp_path / "scan.tiff"
    frames[0].save(path, save_all=True, append_images=frames[1:])

    parsed = extract_document_text(path, "TIFF")
    assert parsed.used_ocr is True and parsed.unit_count == 2
    assert "--- Page 2 ---" in parsed.raw_text
    upper = parsed.raw_text.upper()
    assert "TIF-501" in upper and "845.25" in upper


def test_upload_limits(client, monkeypatch) -> None:
    c, headers = client
    from app import documents, parser

    monkeypatch.setattr(parser, "MAX_UPLOAD_BYTES", 1000)
    monkeypatch.setattr(documents, "MAX_UPLOAD_BYTES", 1000)
    too_big = c.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("big.csv", b"a,b\n" * 400, "text/csv"))],
    )
    assert too_big.status_code == 400 and "20 MB" in too_big.json()["detail"]

    empty = c.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("empty.csv", b"", "text/csv"))],
    )
    assert empty.status_code == 400

    many = [("files", (f"f{i}.csv", b"a,b\n", "text/csv")) for i in range(51)]
    assert c.post("/api/documents/upload", headers=headers, files=many).status_code == 400
