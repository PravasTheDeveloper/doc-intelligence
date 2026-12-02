from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.auth import seed_demo_user
from app.crossverify import compare_extracted
from app.db import init_db
from app.main import app


def _pdf_bytes(invoice_number: str, tax: str, total: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    lines = [
        "Care Supply Partners",
        f"Invoice No: {invoice_number}",
        "Invoice Date: 2026-11-25",
        "Bill To: Care Guide Clinic",
        "Description | Qty | Unit Price | Amount",
        "Nitrile Gloves | 2 | 50.00 | 100.00",
        "Face Masks | 4 | 25.00 | 100.00",
        "Subtotal: 200.00 USD",
        f"Tax: {tax} USD",
        f"Total: {total} USD",
    ]
    y = 760
    for line in lines:
        c.drawString(72, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def _xlsx_bytes(invoice_number: str, tax: float, total: float) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Invoice"
    for row in (
        ["Supplier", "Care Supply Partners Ltd"],
        ["Invoice No", invoice_number],
        ["Invoice Date", "2026-11-25"],
        ["Bill To", "Care Guide Clinic"],
        ["Currency", "USD"],
        [],
        ["Description", "Qty", "Unit Price", "Amount"],
        ["Nitrile Gloves", 2, 50.0, 100.0],
        ["Face Masks", 4, 25.0, 100.0],
        [],
        ["Subtotal", 200.0],
        ["Tax", tax],
        ["Total", total],
    ):
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "iso.db"
    monkeypatch.setenv("DOC_INTEL_DB_PATH", str(db_path))
    monkeypatch.setenv("DOC_INTEL_STORAGE_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", "test-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    init_db(db_path)
    seed_demo_user()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/auth/login",
        json={"email": "demo@docintelligence.com", "password": "demo12345"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _signup(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/signup",
        json={"name": "Other User", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _upload(client: TestClient, headers: dict[str, str], name: str, data: bytes, mime: str) -> str:
    res = client.post(
        "/api/documents/upload", headers=headers, files=[("files", (name, data, mime))]
    )
    assert res.status_code == 202
    return res.json()[0]["id"]


def test_users_cannot_see_or_modify_each_others_documents(client: TestClient) -> None:
    demo = _login(client)
    other = _signup(client, "other@example.com")

    demo_doc = _upload(client, demo, "demo.pdf", _pdf_bytes("INV-7001", "20.00", "220.00"), "application/pdf")
    other_doc = _upload(client, other, "other.pdf", _pdf_bytes("INV-7001", "20.00", "220.00"), "application/pdf")

    assert [d["id"] for d in client.get("/api/documents", headers=demo).json()] == [demo_doc]
    assert [d["id"] for d in client.get("/api/documents", headers=other).json()] == [other_doc]
    assert [d["id"] for d in client.get("/api/documents/search?q=INV-7001", headers=demo).json()] == [demo_doc]
    assert [
        d["id"] for d in client.get("/api/documents/search?q=Care+Supply&semantic=true", headers=other).json()
    ] == [other_doc]

    # Every per-document endpoint treats another user's document as not found.
    assert client.get(f"/api/documents/{other_doc}", headers=demo).status_code == 404
    assert client.get(f"/api/documents/{other_doc}/status", headers=demo).status_code == 404
    assert client.patch(f"/api/documents/{other_doc}", headers=demo, json={"total": 1}).status_code == 404
    assert client.post(f"/api/documents/{other_doc}/reprocess", headers=demo).status_code == 404
    assert client.get(f"/api/documents/{other_doc}/cross-verify", headers=demo).status_code == 404
    assert (
        client.get(f"/api/documents/{demo_doc}/cross-verify?against={other_doc}", headers=demo).status_code
        == 404
    )

    # The same invoice number uploaded by a different user is not a duplicate for this user.
    detail = client.get(f"/api/documents/{other_doc}", headers=other).json()
    assert not any(v["field"] == "invoice_number" for v in detail["validation_errors"])
    assert detail["needs_review"] is False


def test_pdf_excel_cross_verification_match_and_mismatch(client: TestClient) -> None:
    headers = _login(client)
    pdf_id = _upload(client, headers, "inv.pdf", _pdf_bytes("INV-8001", "20.00", "220.00"), "application/pdf")
    xlsx_id = _upload(client, headers, "inv.xlsx", _xlsx_bytes("INV-8001", 20.0, 220.0), XLSX_MIME)

    # Matching copies: verdict MATCH, supplier suffix ("Ltd") ignored, line items paired.
    results = client.get(f"/api/documents/{xlsx_id}/cross-verify", headers=headers).json()
    assert len(results) == 1
    result = results[0]
    assert result["against_id"] == pdf_id
    assert result["against_file_type"] == "PDF"
    assert result["verdict"] == "MATCH", result
    assert {f["field"]: f["status"] for f in result["fields"]}["total"] == "match"
    assert [li["status"] for li in result["line_items"]] == ["match", "match"]
    detail = client.get(f"/api/documents/{xlsx_id}", headers=headers).json()
    assert not any(v["field"] == "cross_verification" for v in detail["validation_errors"])

    # An Excel copy with different tax/total disagrees with the PDF and is flagged for review.
    bad_id = _upload(client, headers, "inv_bad.xlsx", _xlsx_bytes("INV-8001", 25.0, 225.0), XLSX_MIME)
    bad_detail = client.get(f"/api/documents/{bad_id}", headers=headers).json()
    cross_issues = [v for v in bad_detail["validation_errors"] if v["field"] == "cross_verification"]
    assert cross_issues and all(v["severity"] == "error" for v in cross_issues)
    assert "inv.pdf" in cross_issues[0]["message"]
    assert bad_detail["needs_review"] is True

    pair = client.get(f"/api/documents/{bad_id}/cross-verify?against={pdf_id}", headers=headers).json()
    assert len(pair) == 1 and pair[0]["verdict"] == "MISMATCH"
    statuses = {f["field"]: f for f in pair[0]["fields"]}
    assert statuses["tax"]["status"] == "mismatch" and statuses["tax"]["left"] == 25.0
    assert statuses["total"]["status"] == "mismatch" and statuses["total"]["right"] == 220.0

    # Correcting the values re-runs validation and clears the cross-verification error.
    fixed = client.patch(
        f"/api/documents/{bad_id}", headers=headers, json={"tax": 20.0, "total": 220.0}
    ).json()
    assert not any(v["field"] == "cross_verification" for v in fixed["validation_errors"])

    # Comparing a document with itself is rejected.
    assert client.get(f"/api/documents/{pdf_id}/cross-verify?against={pdf_id}", headers=headers).status_code == 400


def test_pdf_pdf_line_item_comparison_tolerates_ocr_noise() -> None:
    left = {
        "invoice_number": "INV-1", "total": 300.0, "currency": "USD",
        "line_items": [
            {"description": "Digital Infrared Thermometer", "quantity": 2, "unit_price": 100.0, "amount": 200.0},
            {"description": "Courier Delivery", "quantity": 1, "unit_price": 100.0, "amount": 100.0},
        ],
    }
    right = {
        "invoice_number": "inv-1 ", "total": 300.0, "currency": "usd",
        "line_items": [
            {"description": "Digital lnfrared Thermometer", "quantity": 2, "unit_price": 100.0, "amount": 200.0},
            {"description": "Courier Delivery", "quantity": 1, "unit_price": 90.0, "amount": 90.0},
            {"description": "Packaging Fee", "quantity": 1, "unit_price": 10.0, "amount": 10.0},
        ],
    }
    result = compare_extracted(left, right)
    by_desc = {li["description"]: li for li in result["line_items"]}
    assert by_desc["Digital Infrared Thermometer"]["status"] == "match"
    assert by_desc["Courier Delivery"]["status"] == "mismatch"
    assert set(by_desc["Courier Delivery"]["differences"]) == {"unit_price", "amount"}
    assert by_desc["Packaging Fee"]["status"] == "missing"
    assert {f["field"]: f["status"] for f in result["fields"]}["invoice_number"] == "match"
    assert result["verdict"] == "MISMATCH" and result["mismatch_count"] == 2
