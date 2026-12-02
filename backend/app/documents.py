from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from .auth import get_current_user
from .crossverify import compare_extracted, find_counterparts, load_extracted
from .config import get_settings
from .db import db_session
from .parser import IntakeValidationError, validate_upload_metadata
from .pipeline import process_document_job
from .schemas import (
    CorrectionRecordSchema,
    CrossVerificationResult,
    DocumentDetailResponse,
    DocumentListItem,
    DocumentStatusResponse,
    ExtractedFieldsSchema,
    LineItemSchema,
    ProcessingHistorySchema,
    ReprocessResponse,
    UploadQueuedItem,
    UserResponse,
    ValidationErrorSchema,
)
from .search import search_documents
from .validator import validate_extracted_document

router = APIRouter(prefix="/api/documents", tags=["documents"])

EDITABLE_FIELDS = {
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
    "line_items",
}
NUMERIC_FIELDS = {"subtotal", "tax", "total"}
VALID_STATUS_FILTERS = {"QUEUED", "PROCESSING", "DONE", "FAILED"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_filename(name: str) -> str:
    base = Path(name).name
    return re.sub(r"[^A-Za-z0-9._\-]", "_", base)


def _row_to_list_item(row: sqlite3.Row) -> DocumentListItem:
    keys = row.keys()
    return DocumentListItem(
        invoice_number=row["invoice_number"] if "invoice_number" in keys else None,
        id=row["id"],
        filename=row["filename"],
        file_type=row["file_type"],
        status=row["status"],
        supplier_name=row["supplier_name"],
        total=row["total"],
        currency=row["currency"],
        needs_review=bool(row["needs_review"]),
        created_at=row["created_at"],
    )


def _get_owned_document(
    conn: sqlite3.Connection, document_id: str, user_id: str, columns: str = "*"
) -> sqlite3.Row:
    """Fetch a document owned by user_id. Other users' documents look like 404s."""
    row = conn.execute(
        f"SELECT {columns} FROM documents WHERE id = ? AND user_id = ?",
        (document_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return row


def _load_document_detail(
    conn: sqlite3.Connection, document_id: str, user_id: str
) -> DocumentDetailResponse:
    doc_row = conn.execute(
        "SELECT * FROM documents WHERE id = ? AND user_id = ?",
        (document_id, user_id),
    ).fetchone()
    if doc_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    ext_row = conn.execute(
        "SELECT * FROM extracted_data WHERE document_id = ?", (document_id,)
    ).fetchone()
    extracted_fields: ExtractedFieldsSchema | None = None
    if ext_row is not None:
        raw_items = json.loads(ext_row["line_items_json"] or "[]")
        raw_conf = json.loads(ext_row["confidence_json"] or "{}")
        extracted_fields = ExtractedFieldsSchema(
            invoice_number=ext_row["invoice_number"],
            invoice_date=ext_row["invoice_date"],
            supplier_name=ext_row["supplier_name"],
            customer_name=ext_row["customer_name"],
            subtotal=ext_row["subtotal"],
            tax=ext_row["tax"],
            total=ext_row["total"],
            currency=ext_row["currency"],
            line_items=[LineItemSchema(**item) for item in raw_items],
            confidence={k: float(v) for k, v in raw_conf.items()},
            extraction_mode=ext_row["extraction_mode"] or "local_fallback",
        )

    val_rows = conn.execute(
        """
        SELECT field, message, severity
        FROM validation_errors
        WHERE document_id = ?
        ORDER BY created_at ASC
        """,
        (document_id,),
    ).fetchall()

    hist_rows = conn.execute(
        """
        SELECT timestamp, status, message
        FROM processing_history
        WHERE document_id = ?
        ORDER BY timestamp ASC
        """,
        (document_id,),
    ).fetchall()

    corr_rows = conn.execute(
        """
        SELECT id, field, old_value, new_value, corrected_at, user_id
        FROM corrections
        WHERE document_id = ?
        ORDER BY corrected_at DESC
        """,
        (document_id,),
    ).fetchall()

    corrections: list[CorrectionRecordSchema] = []
    for c in corr_rows:
        try:
            old_val = json.loads(c["old_value"]) if c["old_value"] is not None else None
        except Exception:
            old_val = c["old_value"]
        try:
            new_val = json.loads(c["new_value"]) if c["new_value"] is not None else None
        except Exception:
            new_val = c["new_value"]
        corrections.append(
            CorrectionRecordSchema(
                id=c["id"],
                field=c["field"],
                old_value=old_val,
                new_value=new_val,
                corrected_at=c["corrected_at"],
                user_id=c["user_id"],
            )
        )

    return DocumentDetailResponse(
        id=doc_row["id"],
        filename=doc_row["filename"],
        file_type=doc_row["file_type"],
        status=doc_row["status"],
        supplier_name=doc_row["supplier_name"],
        total=doc_row["total"],
        currency=doc_row["currency"],
        needs_review=bool(doc_row["needs_review"]),
        created_at=doc_row["created_at"],
        extracted_fields=extracted_fields,
        validation_errors=[
            ValidationErrorSchema(
                field=v["field"], message=v["message"], severity=v["severity"]
            )
            for v in val_rows
        ],
        raw_text=doc_row["raw_text"] or "",
        processing_history=[
            ProcessingHistorySchema(
                timestamp=h["timestamp"], status=h["status"], message=h["message"]
            )
            for h in hist_rows
        ],
        corrections=corrections,
    )


@router.post("/upload", response_model=list[UploadQueuedItem], status_code=202)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    current_user: UserResponse = Depends(get_current_user),
) -> list[UploadQueuedItem]:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file must be uploaded.",
        )

    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)

    prepared: list[tuple[str, str, str, bytes]] = []
    for upload in files:
        content = await upload.read()
        try:
            file_type = validate_upload_metadata(upload.filename, len(content))
        except IntakeValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        doc_id = f"doc-{uuid.uuid4().hex[:12]}"
        prepared.append((doc_id, upload.filename or "document", file_type, content))

    queued_items: list[UploadQueuedItem] = []
    now = _utc_now()

    with db_session() as conn:
        for doc_id, filename, file_type, content in prepared:
            disk_path = settings.storage_dir / f"{doc_id}_{_safe_filename(filename)}"
            disk_path.write_bytes(content)

            conn.execute(
                """
                INSERT INTO documents (
                    id, user_id, filename, file_type, file_path, status, progress,
                    needs_review, raw_text, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'QUEUED', 0, 0, '', ?, ?)
                """,
                (
                    doc_id,
                    current_user.id,
                    filename,
                    file_type,
                    str(disk_path),
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO processing_history (id, document_id, timestamp, status, message)
                VALUES (?, ?, ?, 'QUEUED', ?)
                """,
                (
                    f"hist-{uuid.uuid4().hex[:12]}",
                    doc_id,
                    now,
                    "Document uploaded and queued for processing.",
                ),
            )
            queued_items.append(
                UploadQueuedItem(id=doc_id, filename=filename, status="QUEUED")
            )

    for doc_id, _, _, _ in prepared:
        background_tasks.add_task(process_document_job, doc_id)

    return queued_items


@router.get("", response_model=list[DocumentListItem])
def list_documents_endpoint(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str = Query(default=""),
    needs_review: bool | None = Query(default=None),
    current_user: UserResponse = Depends(get_current_user),
) -> list[DocumentListItem]:
    if status_filter:
        normalized_status = status_filter.strip().upper()
        if normalized_status not in VALID_STATUS_FILTERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status filter '{status_filter}'.",
            )
    else:
        normalized_status = None

    with db_session() as conn:
        rows = search_documents(
            conn, search, semantic=False, user_id=current_user.id
        )

    results: list[DocumentListItem] = []
    for row in rows:
        if normalized_status and row["status"] != normalized_status:
            continue
        if needs_review is not None and bool(row["needs_review"]) != needs_review:
            continue
        results.append(_row_to_list_item(row))
    return results


@router.get("/search", response_model=list[DocumentListItem])
def search_documents_endpoint(
    q: str = Query(default=""),
    semantic: bool = Query(default=False),
    current_user: UserResponse = Depends(get_current_user),
) -> list[DocumentListItem]:
    with db_session() as conn:
        rows = search_documents(
            conn, q, semantic=semantic, user_id=current_user.id
        )
    return [_row_to_list_item(row) for row in rows]


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document_detail(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
) -> DocumentDetailResponse:
    with db_session() as conn:
        return _load_document_detail(conn, document_id, current_user.id)


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
def get_document_status(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
) -> DocumentStatusResponse:
    with db_session() as conn:
        row = _get_owned_document(
            conn, document_id, current_user.id, "status, progress"
        )
    return DocumentStatusResponse(status=row["status"], progress=row["progress"])


@router.patch("/{document_id}", response_model=DocumentDetailResponse)
def patch_document(
    document_id: str,
    payload: dict[str, Any] = Body(...),
    current_user: UserResponse = Depends(get_current_user),
) -> DocumentDetailResponse:
    updates = (
        payload.get("extracted_fields")
        if isinstance(payload.get("extracted_fields"), dict)
        else payload
    )
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field must be provided to update.",
        )

    invalid_keys = set(updates.keys()) - EDITABLE_FIELDS
    if invalid_keys:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported field(s) for correction: {', '.join(sorted(invalid_keys))}.",
        )

    with db_session() as conn:
        doc_row = _get_owned_document(
            conn, document_id, current_user.id, "id, raw_text"
        )

        ext_row = conn.execute(
            "SELECT * FROM extracted_data WHERE document_id = ?", (document_id,)
        ).fetchone()
        if ext_row is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Extracted fields are not available for this document yet.",
            )

        current_data: dict[str, Any] = {
            "invoice_number": ext_row["invoice_number"],
            "invoice_date": ext_row["invoice_date"],
            "supplier_name": ext_row["supplier_name"],
            "customer_name": ext_row["customer_name"],
            "subtotal": ext_row["subtotal"],
            "tax": ext_row["tax"],
            "total": ext_row["total"],
            "currency": ext_row["currency"],
            "line_items": json.loads(ext_row["line_items_json"] or "[]"),
        }

        now = _utc_now()
        for field, raw_new in updates.items():
            if field in NUMERIC_FIELDS and raw_new is not None:
                try:
                    new_val: Any = float(raw_new)
                except (TypeError, ValueError) as exc:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Field '{field}' must be numeric.",
                    ) from exc
            elif field == "line_items":
                if not isinstance(raw_new, list):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Field 'line_items' must be a list.",
                    )
                new_val = [LineItemSchema(**item).model_dump() for item in raw_new]
            else:
                new_val = raw_new.strip() if isinstance(raw_new, str) else raw_new

            old_val = current_data.get(field)
            if old_val != new_val:
                conn.execute(
                    """
                    INSERT INTO corrections (
                        id, document_id, user_id, field, old_value, new_value, corrected_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"corr-{uuid.uuid4().hex[:12]}",
                        document_id,
                        current_user.id,
                        field,
                        json.dumps(old_val),
                        json.dumps(new_val),
                        now,
                    ),
                )
                current_data[field] = new_val

        validation_issues = validate_extracted_document(
            current_data,
            raw_text=doc_row["raw_text"] or "",
            conn=conn,
            document_id=document_id,
        )
        needs_review = 1 if validation_issues else 0

        conn.execute(
            """
            UPDATE extracted_data
            SET invoice_number = ?, invoice_date = ?, supplier_name = ?,
                customer_name = ?, subtotal = ?, tax = ?, total = ?,
                currency = ?, line_items_json = ?, updated_at = ?
            WHERE document_id = ?
            """,
            (
                current_data["invoice_number"],
                current_data["invoice_date"],
                current_data["supplier_name"],
                current_data["customer_name"],
                current_data["subtotal"],
                current_data["tax"],
                current_data["total"],
                current_data["currency"],
                json.dumps(current_data["line_items"]),
                now,
                document_id,
            ),
        )

        conn.execute(
            "DELETE FROM validation_errors WHERE document_id = ?",
            (document_id,),
        )
        for issue in validation_issues:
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

        conn.execute(
            """
            UPDATE documents
            SET supplier_name = ?, total = ?, currency = ?, needs_review = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                current_data["supplier_name"],
                current_data["total"],
                current_data["currency"],
                needs_review,
                now,
                document_id,
            ),
        )

        return _load_document_detail(conn, document_id, current_user.id)


@router.post("/{document_id}/reprocess", response_model=ReprocessResponse)
def reprocess_document_endpoint(
    document_id: str,
    background_tasks: BackgroundTasks,
    current_user: UserResponse = Depends(get_current_user),
) -> ReprocessResponse:
    with db_session() as conn:
        row = _get_owned_document(conn, document_id, current_user.id, "id, status")
        if row["status"] != "FAILED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only FAILED documents can be reprocessed.",
            )

        now = _utc_now()
        conn.execute(
            """
            UPDATE documents
            SET status = 'QUEUED', progress = 0, needs_review = 0, updated_at = ?
            WHERE id = ?
            """,
            (now, document_id),
        )
        conn.execute(
            "DELETE FROM validation_errors WHERE document_id = ?",
            (document_id,),
        )
        conn.execute(
            """
            INSERT INTO processing_history (id, document_id, timestamp, status, message)
            VALUES (?, ?, ?, 'QUEUED', ?)
            """,
            (
                f"hist-{uuid.uuid4().hex[:12]}",
                document_id,
                now,
                "Reprocess requested; document queued.",
            ),
        )

    background_tasks.add_task(process_document_job, document_id)
    return ReprocessResponse(status="QUEUED")


@router.get(
    "/{document_id}/cross-verify",
    response_model=list[CrossVerificationResult],
)
def cross_verify_document(
    document_id: str,
    against: str | None = Query(default=None),
    current_user: UserResponse = Depends(get_current_user),
) -> list[CrossVerificationResult]:
    """Compare this document with other copies of the same invoice.

    With `against`, compares with that one document (any of the user's documents, e.g. a PDF
    against an Excel export). Without it, compares with every document that carries the same
    invoice number.
    """
    with db_session() as conn:
        _get_owned_document(conn, document_id, current_user.id, "id")
        fields = load_extracted(conn, document_id)
        if fields is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Extracted fields are not available for this document yet.",
            )

        if against:
            if against == document_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="A document cannot be cross-verified against itself.",
                )
            targets = [
                _get_owned_document(
                    conn, against, current_user.id, "id, filename, file_type"
                )
            ]
        else:
            targets = find_counterparts(conn, document_id, fields.get("invoice_number"))

        results: list[CrossVerificationResult] = []
        for target in targets:
            other_fields = load_extracted(conn, target["id"])
            if other_fields is None:
                if against:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="The other document has no extracted fields yet.",
                    )
                continue
            comparison = compare_extracted(fields, other_fields)
            results.append(
                CrossVerificationResult(
                    document_id=document_id,
                    against_id=target["id"],
                    against_filename=target["filename"],
                    against_file_type=target["file_type"],
                    **comparison,
                )
            )
        return results
