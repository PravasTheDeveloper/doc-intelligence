from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

import httpx

from .config import get_settings

EXTRACTION_SYSTEM_PROMPT = """You are an AI invoice and receipt data extraction engine.
Extract structured fields from the provided document text and return valid JSON only.
Never guess or invent missing values; set missing fields to null.
Return this exact JSON structure:
{
  "invoice_number": string | null,
  "invoice_date": "YYYY-MM-DD" | null,
  "supplier_name": string | null,
  "customer_name": string | null,
  "subtotal": number | null,
  "tax": number | null,
  "total": number | null,
  "currency": string | null,
  "line_items": [
    {
      "description": string,
      "quantity": number,
      "unit_price": number,
      "amount": number
    }
  ],
  "confidence": {
    "invoice_number": number,
    "invoice_date": number,
    "supplier_name": number,
    "customer_name": number,
    "subtotal": number,
    "tax": number,
    "total": number,
    "currency": number,
    "line_items": number
  }
}
Confidence scores must be floats between 0.0 and 1.0."""

CURRENCY_CODES = ("USD", "EUR", "GBP", "BDT", "CAD", "AUD", "JPY", "INR")
SYMBOL_TO_CURRENCY = {
    "$": "USD",
    "€": "EUR",
    "£": "GBP",
    "৳": "BDT",
}


def _clean_number(raw: str | float | int | None) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return round(float(raw), 4)
    text = str(raw).strip()
    if not text:
        return None
    # Strip currency codes/symbols and commas.
    cleaned = re.sub(r"[^\d.\-]", "", text.replace(",", ""))
    if not cleaned or cleaned in ("-", ".", "-."):
        return None
    try:
        return round(float(cleaned), 4)
    except ValueError:
        return None


def _normalize_date(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
    ):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text if re.match(r"^\d{4}-\d{2}-\d{2}$", text) else None


def _detect_currency(text: str) -> str | None:
    upper = text.upper()
    for code in CURRENCY_CODES:
        if re.search(rf"\b{code}\b", upper):
            return code
    for symbol, code in SYMBOL_TO_CURRENCY.items():
        if symbol in text:
            return code
    return None


def _extract_labeled_value(lines: list[str], labels: tuple[str, ...]) -> str | None:
    for line in lines:
        # Handle pipe-separated spreadsheet rows: "Label | Value"
        if "|" in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if len(parts) >= 2:
                key_lower = parts[0].lower().rstrip(":# ")
                for label in labels:
                    if key_lower == label or key_lower.startswith(f"{label} "):
                        return parts[1]

        # Handle "Label: Value" or "Label Value"
        for label in labels:
            pattern = rf"(?i)^\s*{re.escape(label)}\s*[:#\-]\s*(.+)$"
            m = re.match(pattern, line.strip())
            if m:
                val = m.group(1).strip()
                if val:
                    return val
    return None


def _extract_amount_by_labels(
    lines: list[str], labels: tuple[str, ...], exclude_labels: tuple[str, ...] = ()
) -> float | None:
    for line in lines:
        low = line.lower()
        if any(ex in low for ex in exclude_labels):
            continue

        if "|" in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if len(parts) >= 2:
                key_low = parts[0].lower().rstrip(": ")
                if any(
                    key_low == lbl or key_low.startswith(f"{lbl} ") or lbl in key_low
                    for lbl in labels
                ):
                    num = _clean_number(parts[-1])
                    if num is not None:
                        return num

        for label in labels:
            pattern = rf"(?i)\b{re.escape(label)}\b(?:\s*\([^)]*\))?\s*[:\-]?\s*([A-Z]{{3}})?\s*([$€£৳]?\s*[\d,]+(?:\.\d{{1,2}})?)"
            m = re.search(pattern, line)
            if m:
                num = _clean_number(m.group(2))
                if num is not None:
                    return num
    return None


def _extract_line_items_from_text(lines: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    # First pass: pipe-delimited rows (normalized spreadsheets, CSVs, and structured tables)
    in_table = False
    for line in lines:
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
            low_cells = [p.lower() for p in parts]
            if any("description" in c or "item" in c for c in low_cells) and any(
                "qty" in c or "quantity" in c for c in low_cells
            ):
                in_table = True
                continue
            if in_table:
                non_empty = [p for p in parts if p]
                if len(non_empty) >= 4:
                    desc = non_empty[0]
                    if desc.lower().startswith(("subtotal", "tax", "total", "grand total")):
                        in_table = False
                        continue
                    qty = _clean_number(non_empty[1])
                    unit = _clean_number(non_empty[2])
                    amt = _clean_number(non_empty[3])
                    if desc and qty is not None and unit is not None and amt is not None:
                        items.append(
                            {
                                "description": desc,
                                "quantity": qty,
                                "unit_price": unit,
                                "amount": amt,
                            }
                        )
                elif len(non_empty) <= 2:
                    in_table = False

    if items:
        return items

    # Second pass: space-separated invoice lines: "Item description  2  50.00  100.00"
    row_pattern = re.compile(
        r"^\s*(?P<desc>[A-Za-z][A-Za-z0-9\s\-/,().&]{2,}?)\s+"
        r"(?P<qty>\d+(?:\.\d+)?)\s+"
        r"[$€£৳]?(?P<unit>\d[\d,]*(?:\.\d{1,2})?)\s+"
        r"[$€£৳]?(?P<amt>\d[\d,]*(?:\.\d{1,2})?)\s*$"
    )
    for line in lines:
        low = line.strip().lower()
        if low.startswith(("subtotal", "tax", "total", "invoice", "bill to", "supplier", "date")):
            continue
        m = row_pattern.match(line)
        if m:
            qty = _clean_number(m.group("qty"))
            unit = _clean_number(m.group("unit"))
            amt = _clean_number(m.group("amt"))
            if qty is not None and unit is not None and amt is not None:
                items.append(
                    {
                        "description": m.group("desc").strip(),
                        "quantity": qty,
                        "unit_price": unit,
                        "amount": amt,
                    }
                )

    return items


def extract_with_local_rules(
    raw_text: str, used_ocr: bool = False
) -> dict[str, Any]:
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    ocr_penalty = 0.08 if used_ocr else 0.0

    invoice_number = _extract_labeled_value(
        lines,
        ("invoice number", "invoice no", "invoice #", "inv no", "inv #", "receipt no", "receipt #"),
    )
    if invoice_number:
        # Take first token if trailing date/text is on same line
        token_match = re.match(r"^([A-Za-z0-9\-_/]+)", invoice_number)
        if token_match:
            invoice_number = token_match.group(1)

    raw_date = _extract_labeled_value(
        lines, ("invoice date", "date", "issued date", "bill date")
    )
    if raw_date:
        date_match = re.search(
            r"(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4}|[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})",
            raw_date,
        )
        invoice_date = _normalize_date(date_match.group(1) if date_match else raw_date)
    else:
        invoice_date = None

    supplier_name = _extract_labeled_value(
        lines, ("supplier name", "supplier", "vendor", "from", "seller")
    )
    if not supplier_name:
        # Heuristic: first non-header, non-page/sheet line that isn't a key:value field
        for line in lines[:6]:
            if line.startswith("---"):
                continue
            if ":" in line or "|" in line:
                continue
            if any(w in line.lower() for w in ("invoice", "receipt", "bill to", "date", "page")):
                continue
            if len(line) >= 3:
                supplier_name = line
                break

    customer_name = _extract_labeled_value(
        lines, ("customer name", "customer", "bill to", "billed to", "client")
    )

    subtotal = _extract_amount_by_labels(lines, ("subtotal", "sub total", "net amount"))
    tax = _extract_amount_by_labels(lines, ("tax", "vat", "gst"))
    total = _extract_amount_by_labels(
        lines,
        ("grand total", "total amount", "amount due", "balance due", "total"),
        exclude_labels=("subtotal", "sub total"),
    )
    currency = _extract_labeled_value(lines, ("currency",))
    if currency:
        curr_match = re.search(r"\b([A-Z]{3})\b", currency.upper())
        currency = curr_match.group(1) if curr_match else _detect_currency(raw_text)
    else:
        currency = _detect_currency(raw_text)

    line_items = _extract_line_items_from_text(lines)

    def _conf(val: Any, base: float) -> float:
        if val is None or (isinstance(val, list) and len(val) == 0):
            return 0.0
        return round(max(0.1, min(1.0, base - ocr_penalty)), 2)

    confidence = {
        "invoice_number": _conf(invoice_number, 0.94),
        "invoice_date": _conf(invoice_date, 0.92),
        "supplier_name": _conf(supplier_name, 0.88),
        "customer_name": _conf(customer_name, 0.88),
        "subtotal": _conf(subtotal, 0.92),
        "tax": _conf(tax, 0.90),
        "total": _conf(total, 0.95),
        "currency": _conf(currency, 0.93),
        "line_items": _conf(line_items, 0.87),
    }

    return {
        "invoice_number": invoice_number,
        "invoice_date": invoice_date,
        "supplier_name": supplier_name,
        "customer_name": customer_name,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "currency": currency,
        "line_items": line_items,
        "confidence": confidence,
        "extraction_mode": "local_fallback",
    }


def extract_invoice_fields(
    raw_text: str, used_ocr: bool = False
) -> dict[str, Any]:
    """Use OpenAI-compatible LLM when OPENAI_API_KEY is configured, else local fallback."""
    settings = get_settings()
    if settings.openai_api_key:
        try:
            response = httpx.post(
                f"{settings.openai_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.openai_model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                        {"role": "user", "content": raw_text[:12000]},
                    ],
                },
                timeout=30.0,
            )
            response.raise_for_status()
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            parsed["invoice_date"] = _normalize_date(parsed.get("invoice_date"))
            for num_key in ("subtotal", "tax", "total"):
                parsed[num_key] = _clean_number(parsed.get(num_key))
            parsed.setdefault("line_items", [])
            parsed.setdefault("confidence", {})
            parsed["extraction_mode"] = "llm"
            return parsed
        except Exception:
            pass

    return extract_with_local_rules(raw_text, used_ocr=used_ocr)
