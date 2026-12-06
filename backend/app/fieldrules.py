"""Rules for what a value of each invoice field may look like.

Used by the corrections API (PATCH) to reject malformed input with a clear 422 message, so
nothing invalid is stored. Business checks (totals add up, duplicates, ...) live in validator.py
and only flag a document for review.
"""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

TEXT_FIELDS = ("invoice_number", "supplier_name", "customer_name")
NUMERIC_FIELDS = ("subtotal", "tax", "total")
EDITABLE_FIELDS = frozenset((*TEXT_FIELDS, *NUMERIC_FIELDS, "invoice_date", "currency", "line_items"))

TEXT_MAX_LENGTH = {"invoice_number": 64, "supplier_name": 200, "customer_name": 200}
DESCRIPTION_MAX_LENGTH = 500
MAX_LINE_ITEMS = 500
# Larger than any real invoice; stops overflow-sized numbers being stored.
MAX_ABS_AMOUNT = 1e12

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CURRENCY_CODE_RE = re.compile(r"^[A-Z]{3}$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class FieldValueError(ValueError):
    """A correction value that cannot be stored."""


def is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean_number(value: Any, label: str, *, allow_none: bool = True) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if allow_none:
            return None
        raise FieldValueError(f"{label} is required.")
    if isinstance(value, bool):
        raise FieldValueError(f"{label} must be a number.")
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError as exc:
            raise FieldValueError(f"{label} must be a number.") from exc
    if not isinstance(value, (int, float)):
        raise FieldValueError(f"{label} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise FieldValueError(f"{label} must be a finite number.")
    if abs(number) > MAX_ABS_AMOUNT:
        raise FieldValueError(f"{label} is too large.")
    return round(number, 4)


def clean_text(value: Any, label: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise FieldValueError(f"{label} must be text.")
    cleaned = " ".join(CONTROL_CHARS_RE.sub(" ", value).split())
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise FieldValueError(f"{label} must be at most {max_length} characters.")
    return cleaned


def clean_date(value: Any) -> str | None:
    text = clean_text(value, "Invoice date", 10)
    if text is None:
        return None
    if not ISO_DATE_RE.match(text):
        raise FieldValueError("Invoice date must use the format YYYY-MM-DD.")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise FieldValueError(f"Invoice date '{text}' is not a real calendar date.") from exc
    return text


def clean_currency(value: Any) -> str | None:
    text = clean_text(value, "Currency", 3)
    if text is None:
        return None
    code = text.upper()
    if not CURRENCY_CODE_RE.match(code):
        raise FieldValueError("Currency must be a 3-letter code such as USD, EUR or GBP.")
    return code


def clean_line_items(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise FieldValueError("Line items must be a list.")
    if len(value) > MAX_LINE_ITEMS:
        raise FieldValueError(f"At most {MAX_LINE_ITEMS} line items are allowed.")
    items: list[dict[str, Any]] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise FieldValueError(f"Line item {index} must be an object.")
        unknown = set(item) - {"description", "quantity", "unit_price", "amount"}
        if unknown:
            raise FieldValueError(
                f"Line item {index} has unsupported field(s): {', '.join(sorted(unknown))}."
            )
        description = clean_text(
            item.get("description"), f"Line item {index} description", DESCRIPTION_MAX_LENGTH
        )
        if description is None:
            raise FieldValueError(f"Line item {index} description is required.")
        items.append(
            {
                "description": description,
                "quantity": clean_number(
                    item.get("quantity"), f"Line item {index} quantity", allow_none=False
                ),
                "unit_price": clean_number(
                    item.get("unit_price"), f"Line item {index} unit price", allow_none=False
                ),
                "amount": clean_number(
                    item.get("amount"), f"Line item {index} amount", allow_none=False
                ),
            }
        )
    return items


def clean_field(field: str, value: Any) -> Any:
    """Return the value to store for one corrected field, or raise FieldValueError."""
    if field in TEXT_FIELDS:
        label = field.replace("_", " ").capitalize()
        return clean_text(value, label, TEXT_MAX_LENGTH[field])
    if field in NUMERIC_FIELDS:
        return clean_number(value, field.capitalize())
    if field == "invoice_date":
        return clean_date(value)
    if field == "currency":
        return clean_currency(value)
    if field == "line_items":
        return clean_line_items(value)
    raise FieldValueError(f"Unsupported field for correction: {field}.")
