"""Cross-verification of the same invoice across documents (PDF <-> PDF, PDF <-> Excel/CSV/image).

Two documents are treated as copies of the same invoice when their normalized invoice numbers
match. Their extracted header fields and line items are compared, and every disagreement is
reported so a reviewer can see exactly where the copies diverge.
"""

from __future__ import annotations

import json
import re
import sqlite3
from difflib import SequenceMatcher
from typing import Any

AMOUNT_TOLERANCE = 0.01
LINE_MATCH_THRESHOLD = 0.8

# Fields where a disagreement means the copies contradict each other financially/legally.
ERROR_FIELDS = ("invoice_number", "invoice_date", "subtotal", "tax", "total", "currency")
# Fields where OCR noise or naming variations are common, so a mismatch is only a warning.
WARNING_FIELDS = ("supplier_name", "customer_name")
NUMERIC_FIELDS = {"subtotal", "tax", "total"}

COMPANY_SUFFIXES = {
    "ltd", "limited", "inc", "incorporated", "co", "company", "corp",
    "corporation", "llc", "plc", "gmbh", "pvt", "private",
}


def normalize_invoice_number(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


def _normalize_text(value: Any, strip_company_suffix: bool = False) -> str:
    tokens = re.findall(r"[a-z0-9]+", str(value or "").lower())
    if strip_company_suffix:
        tokens = [t for t in tokens if t not in COMPANY_SUFFIXES]
    return " ".join(tokens)


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _values_match(field: str, left: Any, right: Any) -> bool:
    if field in NUMERIC_FIELDS:
        return abs(float(left) - float(right)) <= AMOUNT_TOLERANCE
    if field == "invoice_number":
        return normalize_invoice_number(left) == normalize_invoice_number(right)
    if field == "currency":
        return str(left).strip().upper() == str(right).strip().upper()
    if field in WARNING_FIELDS:
        return _normalize_text(left, True) == _normalize_text(right, True)
    return str(left).strip() == str(right).strip()


def _compare_fields(left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for field in (*ERROR_FIELDS, *WARNING_FIELDS):
        lval, rval = left.get(field), right.get(field)
        if _is_blank(lval) and _is_blank(rval):
            continue
        if _is_blank(lval) or _is_blank(rval):
            checks.append(
                {"field": field, "left": lval, "right": rval,
                 "status": "missing", "severity": "warning"}
            )
            continue
        if _values_match(field, lval, rval):
            checks.append(
                {"field": field, "left": lval, "right": rval,
                 "status": "match", "severity": None}
            )
        else:
            checks.append(
                {"field": field, "left": lval, "right": rval, "status": "mismatch",
                 "severity": "error" if field in ERROR_FIELDS else "warning"}
            )
    return checks


def _line_item_differences(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    diffs: list[str] = []
    for key in ("quantity", "unit_price", "amount"):
        try:
            lval, rval = float(left.get(key, 0) or 0), float(right.get(key, 0) or 0)
        except (TypeError, ValueError):
            diffs.append(key)
            continue
        if abs(lval - rval) > AMOUNT_TOLERANCE:
            diffs.append(key)
    return diffs


def _compare_line_items(
    left_items: list[dict[str, Any]], right_items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Pair line items by most similar description (tolerates OCR noise), then compare amounts."""
    candidates: list[tuple[float, int, int]] = []
    for i, litem in enumerate(left_items):
        ldesc = _normalize_text(litem.get("description"))
        for j, ritem in enumerate(right_items):
            score = SequenceMatcher(None, ldesc, _normalize_text(ritem.get("description"))).ratio()
            if score >= LINE_MATCH_THRESHOLD:
                candidates.append((score, i, j))
    candidates.sort(reverse=True)

    paired_left: dict[int, int] = {}
    used_right: set[int] = set()
    for _, i, j in candidates:
        if i in paired_left or j in used_right:
            continue
        paired_left[i] = j
        used_right.add(j)

    results: list[dict[str, Any]] = []
    for i, litem in enumerate(left_items):
        if i in paired_left:
            ritem = right_items[paired_left[i]]
            diffs = _line_item_differences(litem, ritem)
            results.append({
                "description": litem.get("description") or "",
                "left": litem, "right": ritem,
                "status": "mismatch" if diffs else "match",
                "differences": diffs,
            })
        else:
            results.append({
                "description": litem.get("description") or "",
                "left": litem, "right": None,
                "status": "missing", "differences": ["only in this document"],
            })
    for j, ritem in enumerate(right_items):
        if j not in used_right:
            results.append({
                "description": ritem.get("description") or "",
                "left": None, "right": ritem,
                "status": "missing", "differences": ["only in the other document"],
            })
    return results


def compare_extracted(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    fields = _compare_fields(left, right)
    left_items = left.get("line_items") or []
    right_items = right.get("line_items") or []
    # Only compare line items when both copies have them; a CSV summary without lines
    # is not a contradiction of a PDF that lists them.
    line_items = (
        _compare_line_items(left_items, right_items) if left_items and right_items else []
    )
    mismatch_count = sum(1 for f in fields if f["status"] == "mismatch") + sum(
        1 for li in line_items if li["status"] != "match"
    )
    return {
        "verdict": "MISMATCH" if mismatch_count else "MATCH",
        "mismatch_count": mismatch_count,
        "fields": fields,
        "line_items": line_items,
    }


def load_extracted(conn: sqlite3.Connection, document_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM extracted_data WHERE document_id = ?", (document_id,)
    ).fetchone()
    if row is None:
        return None
    return {
        "invoice_number": row["invoice_number"],
        "invoice_date": row["invoice_date"],
        "supplier_name": row["supplier_name"],
        "customer_name": row["customer_name"],
        "subtotal": row["subtotal"],
        "tax": row["tax"],
        "total": row["total"],
        "currency": row["currency"],
        "line_items": json.loads(row["line_items_json"] or "[]"),
    }


def find_counterparts(
    conn: sqlite3.Connection, document_id: str, invoice_number: Any
) -> list[sqlite3.Row]:
    """Other documents of the same owner that carry the same invoice number."""
    normalized = normalize_invoice_number(invoice_number)
    if not normalized:
        return []
    return conn.execute(
        """
        SELECT d.id, d.filename, d.file_type
        FROM documents d
        JOIN extracted_data e ON e.document_id = d.id
        WHERE d.id != ?
          AND d.user_id = (SELECT user_id FROM documents WHERE id = ?)
          AND UPPER(REPLACE(REPLACE(TRIM(e.invoice_number), ' ', ''), char(9), '')) = ?
        ORDER BY d.created_at ASC
        """,
        (document_id, document_id, normalized),
    ).fetchall()


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def cross_verification_issues(
    conn: sqlite3.Connection, document_id: str, extracted: dict[str, Any]
) -> list[dict[str, str]]:
    """Validation issues for disagreements between this document and its counterparts."""
    issues: list[dict[str, str]] = []
    for other in find_counterparts(conn, document_id, extracted.get("invoice_number")):
        other_fields = load_extracted(conn, other["id"])
        if other_fields is None:
            continue
        result = compare_extracted(extracted, other_fields)
        if result["verdict"] == "MATCH":
            continue

        details: list[str] = []
        has_error = False
        for f in result["fields"]:
            if f["status"] == "mismatch":
                details.append(f"{f['field']} {_fmt(f['left'])} vs {_fmt(f['right'])}")
                has_error = has_error or f["severity"] == "error"
        for li in result["line_items"]:
            if li["status"] != "match":
                details.append(f"line item '{li['description']}' ({', '.join(li['differences'])})")
                has_error = True

        issues.append({
            "field": "cross_verification",
            "message": (
                f"Cross-verification with '{other['filename']}' ({other['file_type']}) found "
                f"{result['mismatch_count']} mismatch(es): " + "; ".join(details) + "."
            ),
            "severity": "error" if has_error else "warning",
        })
    return issues
