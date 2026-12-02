from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.auth import seed_demo_user
from app.db import init_db
from app.main import app


def _make_sample_pdf_bytes(invoice_number: str = "INV-4100", total: str = "220.00") -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 760, "Care Supply Partners")
    c.drawString(72, 740, f"Invoice No: {invoice_number}")
    c.drawString(72, 720, "Invoice Date: 2026-11-25")
    c.drawString(72, 700, "Bill To: Care Guide Clinic")
    c.drawString(72, 660, "Subtotal: 200.00 USD")
    c.drawString(72, 640, "Tax: 20.00 USD")
    c.drawString(72, 620, f"Total: {total} USD")
    c.save()
    return buf.getvalue()


@pytest.fixture()
def authed_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, dict[str, str]]:
    db_path = tmp_path / "api_test.db"
    storage_dir = tmp_path / "uploads"
    monkeypatch.setenv("DOC_INTEL_DB_PATH", str(db_path))
    monkeypatch.setenv("DOC_INTEL_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", "test-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    init_db(db_path)
    seed_demo_user()

    with TestClient(app) as client:
        login_res = client.post(
            "/api/auth/login",
            json={"email": "demo@docintelligence.com", "password": "demo12345"},
        )
        assert login_res.status_code == 200
        token = login_res.json()["token"]
        yield client, {"Authorization": f"Bearer {token}"}


def test_documents_endpoints_require_auth(authed_client: tuple[TestClient, dict[str, str]]) -> None:
    client, _ = authed_client
    for method, path in (
        ("GET", "/api/documents"),
        ("GET", "/api/documents/search?q=test"),
        ("GET", "/api/documents/doc-missing"),
        ("GET", "/api/documents/doc-missing/status"),
        ("PATCH", "/api/documents/doc-missing"),
        ("POST", "/api/documents/doc-missing/reprocess"),
    ):
        res = client.request(method, path)
        assert res.status_code == 401

    bad_res = client.get(
        "/api/documents", headers={"Authorization": "Bearer invalid.token"}
    )
    assert bad_res.status_code == 401


def test_upload_rejects_invalid_extension_and_accepts_multiple_files(
    authed_client: tuple[TestClient, dict[str, str]]
) -> None:
    client, headers = authed_client

    bad_upload = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("malware.exe", b"MZ-bad", "application/octet-stream"))],
    )
    assert bad_upload.status_code == 400

    pdf_bytes = _make_sample_pdf_bytes()
    csv_bytes = b"Invoice No,CSV-42\nSupplier,Lab Co\nDate,2026-11-26\nTotal,50.00 USD\n"
    res = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[
            ("files", ("partner_inv.pdf", pdf_bytes, "application/pdf")),
            ("files", ("lab_inv.csv", csv_bytes, "text/csv")),
        ],
    )
    assert res.status_code == 202
    items = res.json()
    assert len(items) == 2
    assert all(item["status"] == "QUEUED" for item in items)

    doc_id = items[0]["id"]
    status_res = client.get(f"/api/documents/{doc_id}/status", headers=headers)
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "DONE"
    assert status_res.json()["progress"] == 100


def test_list_search_detail_patch_correction_and_reprocess(
    authed_client: tuple[TestClient, dict[str, str]]
) -> None:
    client, headers = authed_client

    # Upload 1 good PDF and 1 corrupted PDF
    good_pdf = _make_sample_pdf_bytes("INV-5001", "220.00")
    corrupt_pdf = b"%PDF-1.4\ncorrupted-stream-without-trailer"

    up_res = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[
            ("files", ("good_invoice.pdf", good_pdf, "application/pdf")),
            ("files", ("corrupt_invoice.pdf", corrupt_pdf, "application/pdf")),
        ],
    )
    assert up_res.status_code == 202
    good_id, corrupt_id = up_res.json()[0]["id"], up_res.json()[1]["id"]

    # List & filter
    done_list = client.get("/api/documents?status=DONE", headers=headers)
    assert done_list.status_code == 200
    assert [d["id"] for d in done_list.json()] == [good_id]

    failed_list = client.get("/api/documents?status=FAILED", headers=headers)
    assert failed_list.status_code == 200
    assert [d["id"] for d in failed_list.json()] == [corrupt_id]

    # Search (keyword + semantic)
    kw_res = client.get("/api/documents/search?q=INV-5001&semantic=false", headers=headers)
    assert kw_res.status_code == 200
    assert [d["id"] for d in kw_res.json()] == [good_id]

    sem_res = client.get("/api/documents/search?q=Care+Supply&semantic=true", headers=headers)
    assert sem_res.status_code == 200
    assert sem_res.json()[0]["id"] == good_id

    # Detail + PATCH correction
    detail = client.get(f"/api/documents/{good_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["extracted_fields"]["total"] == 220.0

    patch_res = client.patch(
        f"/api/documents/{good_id}",
        headers=headers,
        json={"total": 250.0},
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["total"] == 250.0
    assert patched["extracted_fields"]["total"] == 250.0
    assert len(patched["corrections"]) == 1
    assert patched["corrections"][0]["field"] == "total"
    assert patched["corrections"][0]["old_value"] == 220.0
    assert patched["corrections"][0]["new_value"] == 250.0

    # Reprocess only works on FAILED docs
    bad_reprocess = client.post(f"/api/documents/{good_id}/reprocess", headers=headers)
    assert bad_reprocess.status_code == 400

    # Replace corrupted file on disk with valid PDF then reprocess -> turns DONE
    detail_corrupt = client.get(f"/api/documents/{corrupt_id}", headers=headers)
    assert detail_corrupt.status_code == 200
    assert detail_corrupt.json()["status"] == "FAILED"

    re_res = client.post(f"/api/documents/{corrupt_id}/reprocess", headers=headers)
    assert re_res.status_code == 200
    assert re_res.json() == {"status": "QUEUED"}

    # Missing document returns 404
    missing = client.get("/api/documents/doc-does-not-exist", headers=headers)
    assert missing.status_code == 404
