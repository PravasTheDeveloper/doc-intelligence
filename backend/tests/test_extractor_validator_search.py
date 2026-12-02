from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.db import db_session, init_db
from app.extractor import extract_invoice_fields
from app.search import get_search_mode, search_documents
from app.validator import validate_extracted_document


def test_extraction_output_shape_and_no_invented_values() -> None:
    sample_text = "\n".join(
        [
            "NORTHSTAR MEDICAL SUPPLIES LTD.",
            "Invoice No: INV-2048",
            "Invoice Date: 2026-11-27",
            "Bill To: Care Guide Clinic",
            "Description | Qty | Unit Price | Amount",
            "Sterile Gloves | 10 | 20.00 | 200.00",
            "Thermometer | 2 | 50.00 | 100.00",
            "Subtotal: 300.00 USD",
            "Tax: 30.00 USD",
            "Total: 330.00 USD",
        ]
    )
    extracted = extract_invoice_fields(sample_text, used_ocr=False)
    assert extracted["extraction_mode"] == "local_fallback"
    assert extracted["invoice_number"] == "INV-2048"
    assert extracted["invoice_date"] == "2026-11-27"
    assert extracted["supplier_name"] == "NORTHSTAR MEDICAL SUPPLIES LTD."
    assert extracted["customer_name"] == "Care Guide Clinic"
    assert extracted["subtotal"] == 300.0
    assert extracted["tax"] == 30.0
    assert extracted["total"] == 330.0
    assert extracted["currency"] == "USD"
    assert len(extracted["line_items"]) == 2
    assert 0.0 < extracted["confidence"]["total"] <= 1.0

    # Missing fields must stay None, never invented.
    sparse = extract_invoice_fields("Only random note without totals")
    assert sparse["invoice_number"] is None
    assert sparse["total"] is None
    assert sparse["confidence"]["total"] == 0.0


def test_validation_rules_all_trigger_appropriately(tmp_path: Path) -> None:
    db_path = tmp_path / "val.db"
    init_db(db_path)

    future_date = (datetime.now(timezone.utc).date() + timedelta(days=10)).isoformat()

    with db_session(db_path) as conn:
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            ("u1", "Tester", "t@example.com", "salt$hash", "2026-11-01T00:00:00Z"),
        )
        conn.execute(
            """
            INSERT INTO documents (
                id, user_id, filename, file_type, file_path, status, progress,
                supplier_name, total, currency, needs_review, raw_text, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "doc-existing",
                "u1",
                "existing.pdf",
                "PDF",
                "/tmp/existing.pdf",
                "DONE",
                100,
                "Apex Medical",
                110.0,
                "USD",
                0,
                "Invoice INV-100",
                "2026-11-01T00:00:00Z",
                "2026-11-01T00:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO extracted_data (
                id, document_id, invoice_number, invoice_date, supplier_name,
                total, currency, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "ext-1",
                "doc-existing",
                "INV-100",
                "2026-11-01",
                "Apex Medical",
                110.0,
                "USD",
                "2026-11-01T00:00:00Z",
            ),
        )

        # Case 1: Missing required fields
        missing_errors = validate_extracted_document(
            {"line_items": []}, raw_text="", conn=conn, document_id="doc-new"
        )
        missing_fields = {e["field"] for e in missing_errors}
        assert {"invoice_number", "invoice_date", "supplier_name", "total", "currency"}.issubset(
            missing_fields
        )

        # Case 2: Arithmetic mismatch + line items diff + duplicate + future date + mixed currency
        bad_doc = {
            "invoice_number": "INV-100",
            "invoice_date": future_date,
            "supplier_name": "Apex Medical",
            "subtotal": 100.02,
            "tax": 10.0,
            "total": 120.0,
            "currency": "USD",
            "line_items": [
                {"description": "Item", "quantity": 1, "unit_price": 100.0, "amount": 100.0}
            ],
        }
        issues = validate_extracted_document(
            bad_doc,
            raw_text="Total 120.00 USD / Alt 110.00 EUR",
            conn=conn,
            document_id="doc-new",
        )
        by_field = {(i["field"], i["severity"]) for i in issues}
        assert ("total", "error") in by_field
        assert ("subtotal", "warning") in by_field
        assert ("invoice_number", "warning") in by_field
        assert ("invoice_date", "error") in by_field
        assert ("currency", "warning") in by_field


def test_keyword_and_semantic_search_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert get_search_mode() == "local_similarity_fallback"

    db_path = tmp_path / "search.db"
    init_db(db_path)
    with db_session(db_path) as conn:
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            ("u1", "Tester", "t@example.com", "salt$hash", "2026-11-01T00:00:00Z"),
        )
        conn.execute(
            """
            INSERT INTO documents (
                id, user_id, filename, file_type, file_path, status, progress,
                supplier_name, total, currency, needs_review, raw_text, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "d1",
                "u1",
                "medical_gloves.pdf",
                "PDF",
                "/tmp/a.pdf",
                "DONE",
                100,
                "Northstar Medical",
                500.0,
                "USD",
                0,
                "Sterile Examination Gloves Digital Thermometer",
                "2026-11-01T00:00:00Z",
                "2026-11-01T00:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO documents (
                id, user_id, filename, file_type, file_path, status, progress,
                supplier_name, total, currency, needs_review, raw_text, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "d2",
                "u1",
                "freight_bill.csv",
                "CSV",
                "/tmp/b.csv",
                "DONE",
                100,
                "Greenfield Logistics",
                250.0,
                "USD",
                0,
                "Cold-Chain Courier Freight Delivery",
                "2026-11-02T00:00:00Z",
                "2026-11-02T00:00:00Z",
            ),
        )

        kw_hits = search_documents(conn, "Northstar", semantic=False)
        assert [r["id"] for r in kw_hits] == ["d1"]

        sem_hits = search_documents(conn, "gloves thermometer", semantic=True)
        assert sem_hits[0]["id"] == "d1"
