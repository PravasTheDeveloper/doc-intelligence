from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_settings
from .db import db_session
from .extractor import extract_invoice_fields
from .parser import DocumentParseError, extract_document_text
from .search import compute_text_embedding
from .splitter import InvoiceSegment, split_into_invoices
from .validator import validate_extracted_document

logger = logging.getLogger(__name__)

# Concurrent model calls when a multi-invoice PDF is split (local rules run one at a time).
LLM_PARALLEL_WORKERS = 4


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


def _mark_failed(document_id: str, reason: str, db_path: Path | None) -> None:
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


def _extract(raw_text: str, used_ocr: bool, label: str) -> tuple[dict[str, Any], list[float] | None]:
    """Model/rule extraction plus the search embedding. Pure: no database access."""
    extracted = extract_invoice_fields(raw_text, used_ocr=used_ocr)
    corpus = " ".join(
        str(p)
        for p in (
            label,
            extracted.get("supplier_name") or "",
            extracted.get("invoice_number") or "",
            raw_text,
        )
        if p
    )
    return extracted, compute_text_embedding(corpus)


def _store_extraction(
    conn: sqlite3.Connection,
    document_id: str,
    raw_text: str,
    extracted: dict[str, Any],
    embedding: list[float] | None,
) -> None:
    """Validate and persist one document's extraction, then mark it DONE."""
    validation_issues = validate_extracted_document(
        extracted, raw_text=raw_text, conn=conn, document_id=document_id
    )
    needs_review = 1 if validation_issues else 0
    now = _utc_now()
    extraction_mode = extracted.get("extraction_mode", "local_fallback")
    values = (
        extracted.get("invoice_number"),
        extracted.get("invoice_date"),
        extracted.get("supplier_name"),
        extracted.get("customer_name"),
        extracted.get("subtotal"),
        extracted.get("tax"),
        extracted.get("total"),
        extracted.get("currency"),
        json.dumps(extracted.get("line_items") or []),
        json.dumps(extracted.get("confidence") or {}),
        extraction_mode,
        json.dumps(embedding) if embedding is not None else None,
        now,
    )

    exists = conn.execute(
        "SELECT 1 FROM extracted_data WHERE document_id = ?", (document_id,)
    ).fetchone()
    if exists is None:
        conn.execute(
            """
            INSERT INTO extracted_data (
                invoice_number, invoice_date, supplier_name, customer_name, subtotal, tax,
                total, currency, line_items_json, confidence_json, extraction_mode,
                embedding_json, updated_at, id, document_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*values, f"ext-{uuid.uuid4().hex[:12]}", document_id),
        )
    else:
        conn.execute(
            """
            UPDATE extracted_data
            SET invoice_number = ?, invoice_date = ?, supplier_name = ?, customer_name = ?,
                subtotal = ?, tax = ?, total = ?, currency = ?, line_items_json = ?,
                confidence_json = ?, extraction_mode = ?, embedding_json = ?, updated_at = ?
            WHERE document_id = ?
            """,
            (*values, document_id),
        )

    _replace_validation_errors(conn, document_id, validation_issues)
    conn.execute(
        """
        UPDATE documents
        SET status = 'DONE', progress = 100, raw_text = ?, supplier_name = ?, total = ?,
            currency = ?, needs_review = ?, extraction_mode = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            raw_text,
            extracted.get("supplier_name"),
            extracted.get("total"),
            extracted.get("currency"),
            needs_review,
            extraction_mode,
            now,
            document_id,
        ),
    )
    _append_history(
        conn,
        document_id,
        "DONE",
        f"Extraction completed ({extraction_mode}) with {len(validation_issues)} validation issue(s).",
    )


def _process_split(
    parent: sqlite3.Row,
    segments: list[InvoiceSegment],
    raw_text: str,
    used_ocr: bool,
    db_path: Path | None,
) -> None:
    """Create one child document per invoice found in a multi-invoice PDF and extract each."""
    parent_id = parent["id"]
    now = _utc_now()
    child_ids: list[str] = []

    with db_session(db_path) as conn:
        # A re-run must not leave the children of an earlier attempt behind.
        conn.execute("DELETE FROM documents WHERE parent_id = ?", (parent_id,))
        conn.execute(
            """
            UPDATE documents
            SET raw_text = ?, progress = 50, extraction_mode = 'split', updated_at = ?
            WHERE id = ?
            """,
            (raw_text, now, parent_id),
        )
        for seg in segments:
            child_id = f"doc-{uuid.uuid4().hex[:12]}"
            child_ids.append(child_id)
            conn.execute(
                """
                INSERT INTO documents (
                    id, user_id, filename, file_type, file_path, status, progress,
                    needs_review, raw_text, parent_id, page_range, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'PROCESSING', 50, 0, ?, ?, ?, ?, ?)
                """,
                (
                    child_id,
                    parent["user_id"],
                    f"{parent['filename']} [{'pages' if '-' in seg.page_range else 'page'} {seg.page_range}]",
                    parent["file_type"],
                    parent["file_path"],
                    seg.text,
                    parent_id,
                    seg.page_range,
                    now,
                    now,
                ),
            )
            _append_history(
                conn,
                child_id,
                "PROCESSING",
                f"Split from '{parent['filename']}' (pages {seg.page_range}).",
            )
        _append_history(
            conn,
            parent_id,
            "PROCESSING",
            f"Found {len(segments)} invoices across {segments[-1].end_page} pages; extracting each.",
        )

    def run(seg: InvoiceSegment) -> tuple[dict[str, Any], list[float] | None] | Exception:
        try:
            return _extract(seg.text, used_ocr, f"{parent['filename']} {seg.page_range}")
        except Exception as exc:  # noqa: BLE001 - one bad invoice must not stop the rest
            return exc

    workers = LLM_PARALLEL_WORKERS if get_settings().openai_api_key else 1
    results: list[Any] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, outcome in enumerate(pool.map(run, segments)):
            results.append(outcome)
            done = index + 1
            if done % 10 == 0 or done == len(segments):
                with db_session(db_path) as conn:
                    conn.execute(
                        "UPDATE documents SET progress = ? WHERE id = ?",
                        (50 + int(45 * done / len(segments)), parent_id),
                    )

    # Store sequentially so duplicate/cross-verification checks see earlier siblings.
    failed = 0
    review = 0
    for child_id, seg, outcome in zip(child_ids, segments, results):
        if isinstance(outcome, Exception):
            failed += 1
            _mark_failed(child_id, f"Extraction failed: {outcome}", db_path)
            continue
        extracted, embedding = outcome
        with db_session(db_path) as conn:
            _store_extraction(conn, child_id, seg.text, extracted, embedding)
            row = conn.execute(
                "SELECT needs_review FROM documents WHERE id = ?", (child_id,)
            ).fetchone()
            review += int(row["needs_review"])

    with db_session(db_path) as conn:
        conn.execute(
            """
            UPDATE documents
            SET status = 'DONE', progress = 100, needs_review = ?, updated_at = ?
            WHERE id = ?
            """,
            (1 if failed or review else 0, _utc_now(), parent_id),
        )
        _replace_validation_errors(conn, parent_id, [])
        _append_history(
            conn,
            parent_id,
            "DONE",
            f"Split into {len(segments)} invoices: {len(segments) - failed} extracted, "
            f"{review} need review, {failed} failed.",
        )


def process_document_job(document_id: str, db_path: Path | None = None) -> None:
    """Parse, OCR, split (multi-invoice PDFs), extract, validate and store a document.

    Any unexpected error marks the document FAILED (with the reason) instead of leaving it
    stuck in PROCESSING.
    """
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, user_id, filename, file_type, file_path, parent_id, page_range
            FROM documents WHERE id = ?
            """,
            (document_id,),
        ).fetchone()
        if row is None:
            return
        conn.execute(
            """
            UPDATE documents
            SET status = 'PROCESSING', progress = 20, updated_at = ?
            WHERE id = ?
            """,
            (_utc_now(), document_id),
        )
        what = f"pages {row['page_range']} of " if row["page_range"] else ""
        _append_history(
            conn,
            document_id,
            "PROCESSING",
            f"Extracting text from {what}{row['file_type']} document.",
        )

    try:
        parsed = extract_document_text(
            Path(row["file_path"]), row["file_type"], page_range=row["page_range"]
        )
    except DocumentParseError as exc:
        _mark_failed(document_id, str(exc), db_path)
        return
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected parse failure for %s", document_id)
        _mark_failed(document_id, f"Unexpected processing failure: {exc}", db_path)
        return

    try:
        # Only an original upload is split; an invoice already cut from a PDF is not re-split.
        if row["file_type"] == "PDF" and not row["parent_id"] and len(parsed.pages) > 1:
            segments = split_into_invoices(parsed.pages)
            if len(segments) > 1:
                _process_split(row, segments, parsed.raw_text, parsed.used_ocr, db_path)
                return

        with db_session(db_path) as conn:
            conn.execute(
                "UPDATE documents SET raw_text = ?, progress = 55, updated_at = ? WHERE id = ?",
                (parsed.raw_text, _utc_now(), document_id),
            )

        extracted, embedding = _extract(parsed.raw_text, parsed.used_ocr, row["filename"])

        with db_session(db_path) as conn:
            conn.execute(
                "UPDATE documents SET progress = 85, updated_at = ? WHERE id = ?",
                (_utc_now(), document_id),
            )
            _store_extraction(conn, document_id, parsed.raw_text, extracted, embedding)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Processing failed for %s", document_id)
        _mark_failed(document_id, f"Unexpected processing failure: {exc}", db_path)
