from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from .crossverify import cross_verification_issues

REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "total")
CURRENCY_MENTION_RE = re.compile(r"\b(USD|EUR|GBP|BDT|CAD|AUD|JPY|INR)\b")


def validate_extracted_document(
    extracted: dict[str, Any],
    raw_text: str,
    conn: sqlite3.Connection | None = None,
    document_id: str | None = None,
) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []

    # 1. Required fields check
    for field in REQUIRED_FIELDS:
        val = extracted.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors.append(
                {
                    "field": field,
                    "message": f"Missing required field '{field}'.",
                    "severity": "error",
                }
            )

    # 2. Numeric consistency: subtotal + tax = total (tolerance 0.01) & line_items sum = subtotal
    subtotal = extracted.get("subtotal")
    tax = extracted.get("tax")
    total = extracted.get("total")
    line_items = extracted.get("line_items") or []

    if subtotal is not None and tax is not None and total is not None:
        expected_total = float(subtotal) + float(tax)
        diff = abs(expected_total - float(total))
        if diff > 0.01:
            errors.append(
                {
                    "field": "total",
                    "message": (
                        f"Subtotal ({float(subtotal):.2f}) + Tax ({float(tax):.2f}) "
                        f"= {expected_total:.2f}, which differs from Total ({float(total):.2f}) by {diff:.2f}."
                    ),
                    "severity": "error",
                }
            )

    if line_items and subtotal is not None:
        line_sum = sum(float(item.get("amount", 0.0)) for item in line_items)
        line_diff = abs(line_sum - float(subtotal))
        if line_diff > 0.01:
            severity = "warning" if line_diff <= 0.05 else "error"
            errors.append(
                {
                    "field": "subtotal",
                    "message": (
                        f"Extracted subtotal ({float(subtotal):.2f}) differs from sum of line items "
                        f"({line_sum:.2f}) by {line_diff:.2f}."
                    ),
                    "severity": severity,
                }
            )

    # 3. Duplicate invoice check (same supplier + invoice_number)
    inv_num = (extracted.get("invoice_number") or "").strip()
    supplier = (extracted.get("supplier_name") or "").strip()
    if conn is not None and inv_num and supplier:
        row = conn.execute(
            """
            SELECT d.id, d.filename
            FROM extracted_data e
            JOIN documents d ON d.id = e.document_id
            WHERE LOWER(TRIM(e.invoice_number)) = LOWER(?)
              AND LOWER(TRIM(e.supplier_name)) = LOWER(?)
              AND (? IS NULL OR d.id != ?)
              AND (
                (SELECT user_id FROM documents WHERE id = ?) IS NULL
                OR d.user_id = (SELECT user_id FROM documents WHERE id = ?)
              )
            LIMIT 1
            """,
            (inv_num, supplier, document_id, document_id, document_id, document_id),
        ).fetchone()
        if row is not None:
            errors.append(
                {
                    "field": "invoice_number",
                    "message": (
                        f"Duplicate invoice '{inv_num}' for supplier '{supplier}' "
                        f"(already stored in '{row['filename']}'). Avoid entering it twice; "
                        "see cross-verification for whether the copies agree."
                    ),
                    "severity": "warning",
                }
            )

    # 4. Date sanity: must not be empty (handled above) and must not be in the future
    inv_date = (extracted.get("invoice_date") or "").strip()
    if inv_date:
        try:
            parsed_date = datetime.strptime(inv_date, "%Y-%m-%d").date()
            today_utc = datetime.now(timezone.utc).date()
            if parsed_date > today_utc:
                errors.append(
                    {
                        "field": "invoice_date",
                        "message": f"Invoice date ({inv_date}) is in the future.",
                        "severity": "error",
                    }
                )
        except ValueError:
            errors.append(
                {
                    "field": "invoice_date",
                    "message": f"Invalid invoice date format '{inv_date}'. Expected YYYY-MM-DD.",
                    "severity": "error",
                }
            )

    # 5. Currency presence and consistency
    currency = (extracted.get("currency") or "").strip().upper()
    if not currency:
        errors.append(
            {
                "field": "currency",
                "message": "Currency is missing.",
                "severity": "error",
            }
        )
    else:
        found_currencies = set(CURRENCY_MENTION_RE.findall(raw_text.upper()))
        if len(found_currencies) > 1:
            joined = ", ".join(sorted(found_currencies))
            errors.append(
                {
                    "field": "currency",
                    "message": f"Multiple currencies detected in document text ({joined}).",
                    "severity": "warning",
                }
            )

    # 6. Cross-verification: other copies of the same invoice (e.g. PDF vs Excel) must agree.
    if conn is not None and document_id is not None:
        errors.extend(cross_verification_issues(conn, document_id, extracted))

    return errors
