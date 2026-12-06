"""Split a multi-invoice PDF (e.g. a 1,000-page batch scan) into one segment per invoice.

A new invoice starts on a page that shows an invoice number different from the one being
collected. Pages with no invoice number (continuation pages, terms, blank pages) stay with
the invoice before them; leading pages without a number join the first invoice. A document
that repeats the same number on every page, or shows none at all, stays one invoice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

INVOICE_NUMBER_RE = re.compile(
    r"(?im)^\s*(?:invoice|inv|receipt|bill)\s*(?:number|no\.?|num|#)\s*[:#\-|]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9\-_/]{1,40})"
)


@dataclass
class InvoiceSegment:
    start_page: int  # 1-based, inclusive
    end_page: int
    invoice_number: str | None
    page_texts: list[str] = field(default_factory=list)

    @property
    def page_range(self) -> str:
        if self.start_page == self.end_page:
            return str(self.start_page)
        return f"{self.start_page}-{self.end_page}"

    @property
    def text(self) -> str:
        return "\n\n".join(
            f"--- Page {self.start_page + i} ---\n{t}" for i, t in enumerate(self.page_texts) if t
        )


def find_invoice_number(page_text: str) -> str | None:
    match = INVOICE_NUMBER_RE.search(page_text or "")
    return match.group(1).upper() if match else None


def split_into_invoices(pages: list[str]) -> list[InvoiceSegment]:
    segments: list[InvoiceSegment] = []
    for index, text in enumerate(pages):
        page_no = index + 1
        number = find_invoice_number(text)
        current = segments[-1] if segments else None

        starts_new = current is None or (
            number is not None
            and current.invoice_number is not None
            and number != current.invoice_number
        )
        if starts_new:
            segments.append(InvoiceSegment(page_no, page_no, number, [text]))
            continue

        assert current is not None
        current.end_page = page_no
        current.page_texts.append(text)
        if current.invoice_number is None and number is not None:
            current.invoice_number = number
    return segments
