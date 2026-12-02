from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import db_session
from .extractor import extract_invoice_fields
from .parser import DocumentParseError, extract_document_text
from .search import compute_text_embedding
from .validator import validate_extracted_document


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append_history(
    conn: sqlite3.Connection, document_id: str, status: str, message: str
) -> None:
    conn.execute(
        """
        INSERT INTO processing_history (id, document_id, timestamp, status, message)
        VALUES (?, ?, ?, ?, ?)
        """,
        (f"hist-{uuid.uuid4().hex[:12]}", document_id, _utc_now(), status, message),
    )


def _replace_validation_errors(
    conn: sqlite3.Connection,
    document_id: str,
    issues: list[dict[str, str]],
) -> None:
    conn.execute(
        "DELETE FROM validation_errors WHERE document_id = ?", (document_id,)
    )
    now = _utc_now()
    for issue in issues:
        conn.execute(
            """
            INSERT INTO validation_errors (id, document_id, field, message, severity, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                f"val-{uuid.uuid4().hex[:12]}",
                document_id,
                issue["field"],
                issue["message"],
                issue["severity"],
                now,
            ),
        )


def process_document_job(document_id: str, db_path: Path | None = None) -> None:
    """Run parsing, OCR, extraction, validation, and status updates in the background."""
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT id, filename, file_type, file_path FROM documents WHERE id = ?",
            (document_id,),
        ).fetchone()
        if row is None:
            return

        file_path = Path(row["file_path"])
        file_type = row["file_type"]
        now = _utc_now()

        conn.execute(
            """
            UPDATE documents
            SET status = 'PROCESSING', progress = 20, updated_at = ?
            WHERE id = ?
            """,
            (now, document_id),
        )
        _append_history(
            conn,
            document_id,
            "PROCESSING",
            f"Extracting text from {file_type} document.",
        )

    try:
        parsed = extract_document_text(file_path, file_type)
    except DocumentParseError as exc:
        reason = str(exc)
        with db_session(db_path) as conn:
            conn.execute(
                """
                UPDATE documents
                SET status = 'FAILED', progress = 100, needs_review = 1, updated_at = ?
                WHERE id = ?
                """,
                (_utc_now(), document_id),
            )
            _replace_validation_errors(
                conn,
                document_id,
                [{"field": "file", "message": reason, "severity": "error"}],
            )
            _append_history(conn, document_id, "FAILED", reason)
        return
    except Exception as exc:
        reason = f"Unexpected processing failure: {exc}"
        with db_session(db_path) as conn:
            conn.execute(
                """
                UPDATE documents
                SET status = 'FAILED', progress = 100, needs_review = 1, updated_at = ?
                WHERE id = ?
                """,
                (_utc_now(), document_id),
            )
            _replace_validation_errors(
                conn,
                document_id,
                [{"field": "file", "message": reason, "severity": "error"}],
            )
            _append_history(conn, document_id, "FAILED", reason)
        return

    with db_session(db_path) as conn:
        conn.execute(
            """
            UPDATE documents
            SET raw_text = ?, progress = 55, updated_at = ?
            WHERE id = ?
            """,
            (parsed.raw_text, _utc_now(), document_id),
        )

    extracted: dict[str, Any] = extract_invoice_fields(
        parsed.raw_text, used_ocr=parsed.used_ocr
    )

    embedding_corpus = " ".join(
        str(p)
        for p in (
            file_path.name,
            extracted.get("supplier_name") or "",
            extracted.get("invoice_number") or "",
            parsed.raw_text,
        )
        if p
    )
    embedding = compute_text_embedding(embedding_corpus)

    with db_session(db_path) as conn:
        conn.execute(
            "UPDATE documents SET progress = 85, updated_at = ? WHERE id = ?",
            (_utc_now(), document_id),
        )

        validation_issues = validate_extracted_document(
            extracted,
            raw_text=parsed.raw_text,
            conn=conn,
            document_id=document_id,
        )
        needs_review = 1 if validation_issues else 0
        now = _utc_now()

        existing_ext = conn.execute(
            "SELECT id FROM extracted_data WHERE document_id = ?",
            (document_id,),
        ).fetchone()

        line_items_json = json.dumps(extracted.get("line_items") or [])
        confidence_json = json.dumps(extracted.get("confidence") or {})
        embedding_json = json.dumps(embedding) if embedding is not None else None
        extraction_mode = extracted.get("extraction_mode", "local_fallback")

        if existing_ext is None:
            conn.execute(
                """
                INSERT INTO extracted_data (
                    id, document_id, invoice_number, invoice_date, supplier_name,
                    customer_name, subtotal, tax, total, currency, line_items_json,
                    confidence_json, extraction_mode, embedding_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"ext-{uuid.uuid4().hex[:12]}",
                    document_id,
                    extracted.get("invoice_number"),
                    extracted.get("invoice_date"),
                    extracted.get("supplier_name"),
                    extracted.get("customer_name"),
                    extracted.get("subtotal"),
                    extracted.get("tax"),
                    extracted.get("total"),
                    extracted.get("currency"),
                    line_items_json,
                    confidence_json,
                    extraction_mode,
                    embedding_json,
                    now,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE extracted_data
                SET invoice_number = ?, invoice_date = ?, supplier_name = ?,
                    customer_name = ?, subtotal = ?, tax = ?, total = ?, currency = ?,
                    line_items_json = ?, confidence_json = ?, extraction_mode = ?,
                    embedding_json = ?, updated_at = ?
                WHERE document_id = ?
                """,
                (
                    extracted.get("invoice_number"),
                    extracted.get("invoice_date"),
                    extracted.get("supplier_name"),
                    extracted.get("customer_name"),
                    extracted.get("subtotal"),
                    extracted.get("tax"),
                    extracted.get("total"),
                    extracted.get("currency"),
                    line_items_json,
                    confidence_json,
                    extraction_mode,
                    embedding_json,
                    now,
                    document_id,
                ),
            )

        _replace_validation_errors(conn, document_id, validation_issues)

        conn.execute(
            """
            UPDATE documents
            SET status = 'DONE', progress = 100, supplier_name = ?, total = ?,
                currency = ?, needs_review = ?, extraction_mode = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                extracted.get("supplier_name"),
                extracted.get("total"),
                extracted.get("currency"),
                needs_review,
                extraction_mode,
                now,
                document_id,
            ),
        )

        msg = (
            f"Extraction completed ({extraction_mode}) with {len(validation_issues)} validation issue(s)."
        )
        _append_history(conn, document_id, "DONE", msg)
