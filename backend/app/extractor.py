from __future__ import annotations

import json
import logging
import math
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
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        number = float(raw)
    else:
        text = str(raw).strip()
        if not text:
            return None
        # Decimal comma ("1.234,56" or "12,50"): the comma is the decimal point.
        if re.search(r",\d{1,2}\D*$", text) and (
            "." not in text or text.rfind(",") > text.rfind(".")
        ):
            text = text.replace(".", "").replace(",", ".")
        # Strip currency codes/symbols and thousands separators.
        cleaned = re.sub(r"[^\d.\-]", "", text.replace(",", ""))
        if not cleaned or cleaned in ("-", ".", "-."):
            return None
        try:
            number = float(cleaned)
        except ValueError:
            return None
    if not math.isfinite(number) or abs(number) > 1e12:
        return None
    return round(number, 4)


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


FIELD_KEYS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
)
CONFIDENCE_KEYS = (*FIELD_KEYS, "line_items")

_NULLABLE_STRING = {"type": ["string", "null"]}
_NULLABLE_NUMBER = {"type": ["number", "null"]}

# Structured Outputs schema: the API guarantees the reply matches this shape.
# Strict mode requires every property to be listed in "required"; missing values are null.
INVOICE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [*FIELD_KEYS, "line_items", "confidence"],
    "properties": {
        "invoice_number": _NULLABLE_STRING,
        "invoice_date": {**_NULLABLE_STRING, "description": "YYYY-MM-DD"},
        "supplier_name": _NULLABLE_STRING,
        "customer_name": _NULLABLE_STRING,
        "subtotal": _NULLABLE_NUMBER,
        "tax": _NULLABLE_NUMBER,
        "total": _NULLABLE_NUMBER,
        "currency": {**_NULLABLE_STRING, "description": "ISO 4217 code, e.g. USD"},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["description", "quantity", "unit_price", "amount"],
                "properties": {
                    "description": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit_price": {"type": "number"},
                    "amount": {"type": "number"},
                },
            },
        },
        "confidence": {
            "type": "object",
            "additionalProperties": False,
            "required": list(CONFIDENCE_KEYS),
            "properties": {key: {"type": "number"} for key in CONFIDENCE_KEYS},
        },
    },
}

logger = logging.getLogger(__name__)


def _is_reasoning_model(model: str) -> bool:
    """GPT-5 family and o-series models take reasoning_effort and reject custom temperature."""
    name = model.lower().split("/")[-1]
    return name.startswith("gpt-5") or bool(re.match(r"^o\d", name))


LLM_TEXT_LIMIT = 12000
LLM_TAIL_CHARS = 4000


def fit_text_for_llm(raw_text: str) -> str:
    """Keep long documents within budget without losing the totals.

    Headers (number, date, parties) sit at the start of an invoice and totals at the end, so a
    long document keeps its beginning and its end and drops the middle.
    """
    if len(raw_text) <= LLM_TEXT_LIMIT:
        return raw_text
    head = raw_text[: LLM_TEXT_LIMIT - LLM_TAIL_CHARS]
    tail = raw_text[-LLM_TAIL_CHARS:]
    return f"{head}\n\n[... middle of document omitted ...]\n\n{tail}"


def build_llm_request(raw_text: str, model: str, reasoning_effort: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {"role": "user", "content": fit_text_for_llm(raw_text)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "invoice_extraction",
                "strict": True,
                "schema": INVOICE_JSON_SCHEMA,
            },
        },
    }
    if _is_reasoning_model(model):
        # Sampling params (temperature/top_p) are rejected by GPT-5.x unless effort is
        # "none", so they are left at their defaults. max_completion_tokens is not sent:
        # with it, GPT-5.4 has been reported to ignore reasoning_effort="none".
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
    else:
        body["temperature"] = 0
    return body


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def sanitize_llm_output(parsed: Any, used_ocr: bool = False) -> dict[str, Any]:
    """Coerce model output into the stored schema; drop anything malformed instead of crashing."""
    if not isinstance(parsed, dict):
        raise ValueError("LLM response is not a JSON object.")

    result: dict[str, Any] = {
        "invoice_number": _clean_text(parsed.get("invoice_number")),
        "invoice_date": _normalize_date(_clean_text(parsed.get("invoice_date"))),
        "supplier_name": _clean_text(parsed.get("supplier_name")),
        "customer_name": _clean_text(parsed.get("customer_name")),
        "subtotal": _clean_number(parsed.get("subtotal")),
        "tax": _clean_number(parsed.get("tax")),
        "total": _clean_number(parsed.get("total")),
    }
    currency = _clean_text(parsed.get("currency"))
    if currency:
        match = re.search(r"\b([A-Za-z]{3})\b", currency)
        currency = match.group(1).upper() if match else None
    result["currency"] = currency

    line_items: list[dict[str, Any]] = []
    raw_items = parsed.get("line_items")
    for item in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(item, dict):
            continue
        desc = _clean_text(item.get("description"))
        qty = _clean_number(item.get("quantity"))
        unit = _clean_number(item.get("unit_price"))
        amount = _clean_number(item.get("amount"))
        if desc is None or amount is None:
            continue
        line_items.append(
            {
                "description": desc,
                "quantity": qty if qty is not None else 1.0,
                "unit_price": unit if unit is not None else amount,
                "amount": amount,
            }
        )
    result["line_items"] = line_items

    raw_conf = parsed.get("confidence")
    raw_conf = raw_conf if isinstance(raw_conf, dict) else {}
    ocr_penalty = 0.05 if used_ocr else 0.0
    confidence: dict[str, float] = {}
    for key in CONFIDENCE_KEYS:
        value = result.get(key)
        if value is None or value == []:
            confidence[key] = 0.0  # never claim confidence in a value that is absent
            continue
        try:
            score = float(raw_conf.get(key, 0.5))
        except (TypeError, ValueError):
            score = 0.5
        confidence[key] = round(max(0.0, min(1.0, score - ocr_penalty)), 2)
    result["confidence"] = confidence
    result["extraction_mode"] = "llm"
    return result


def extract_with_llm(raw_text: str, used_ocr: bool = False) -> dict[str, Any]:
    settings = get_settings()
    response = httpx.post(
        f"{settings.openai_base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        },
        json=build_llm_request(
            raw_text, settings.openai_model, settings.openai_reasoning_effort
        ),
        timeout=settings.openai_timeout_seconds,
    )
    if response.status_code >= 400:
        # Surface the API's own error (e.g. unknown model, unsupported parameter) in logs.
        try:
            detail = response.json().get("error", {}).get("message", response.text)
        except ValueError:
            detail = response.text
        raise RuntimeError(f"LLM API returned {response.status_code}: {detail[:300]}")

    message = response.json()["choices"][0]["message"]
    if message.get("refusal"):
        raise RuntimeError(f"LLM refused the request: {message['refusal'][:200]}")
    return sanitize_llm_output(json.loads(message["content"]), used_ocr=used_ocr)


def extract_invoice_fields(
    raw_text: str, used_ocr: bool = False
) -> dict[str, Any]:
    """Use the configured OpenAI-compatible model when OPENAI_API_KEY is set, else local rules.

    Any LLM failure (network, API error, malformed output) falls back to local rules so a
    document never fails just because the model is unavailable.
    """
    settings = get_settings()
    if settings.openai_api_key:
        try:
            return extract_with_llm(raw_text, used_ocr=used_ocr)
        except Exception as exc:  # noqa: BLE001 - any LLM problem must fall back
            logger.warning(
                "LLM extraction with model '%s' failed, using local rules: %s",
                settings.openai_model,
                exc,
            )

    return extract_with_local_rules(raw_text, used_ocr=used_ocr)
