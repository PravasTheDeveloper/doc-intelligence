from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_EMAIL_LENGTH = 254

DocumentStatus = Literal["QUEUED", "PROCESSING", "DONE", "FAILED"]
ValidationSeverity = Literal["error", "warning"]


class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., max_length=MAX_EMAIL_LENGTH)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = " ".join(CONTROL_CHARS_RE.sub(" ", value).split())
        if not cleaned:
            raise ValueError("Name is required.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password cannot be only spaces.")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Invalid email address.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=MAX_EMAIL_LENGTH)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserResponse(BaseModel):
    id: str
    name: str
    email: str


class AuthResponse(BaseModel):
    token: str
    user: UserResponse


class LineItemSchema(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float


class ExtractedFieldsSchema(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None
    line_items: list[LineItemSchema] = Field(default_factory=list)
    confidence: dict[str, float] = Field(default_factory=dict)
    extraction_mode: str = "local_fallback"


class ValidationErrorSchema(BaseModel):
    field: str
    message: str
    severity: ValidationSeverity


class ProcessingHistorySchema(BaseModel):
    timestamp: str
    status: DocumentStatus
    message: str


class CorrectionRecordSchema(BaseModel):
    id: str
    field: str
    old_value: Any
    new_value: Any
    corrected_at: str
    user_id: str


class UploadQueuedItem(BaseModel):
    id: str
    filename: str
    status: DocumentStatus


class DocumentListItem(BaseModel):
    id: str
    filename: str
    file_type: str
    status: DocumentStatus
    supplier_name: str | None = None
    total: float | None = None
    currency: str | None = None
    needs_review: bool
    created_at: str
    invoice_number: str | None = None
    parent_id: str | None = None
    page_range: str | None = None


class DocumentDetailResponse(DocumentListItem):
    extracted_fields: ExtractedFieldsSchema | None = None
    validation_errors: list[ValidationErrorSchema] = Field(default_factory=list)
    raw_text: str = ""
    processing_history: list[ProcessingHistorySchema] = Field(default_factory=list)
    corrections: list[CorrectionRecordSchema] = Field(default_factory=list)
    # Invoices split out of this file (multi-invoice PDFs); empty for normal documents.
    children: list[DocumentListItem] = Field(default_factory=list)


class DocumentStatusResponse(BaseModel):
    status: DocumentStatus
    progress: int


class ReprocessResponse(BaseModel):
    status: DocumentStatus


CrossCheckStatus = Literal["match", "mismatch", "missing"]


class CrossFieldCheck(BaseModel):
    field: str
    left: Any = None
    right: Any = None
    status: CrossCheckStatus
    severity: ValidationSeverity | None = None


class CrossLineItemCheck(BaseModel):
    description: str
    left: LineItemSchema | None = None
    right: LineItemSchema | None = None
    status: CrossCheckStatus
    differences: list[str] = Field(default_factory=list)


class CrossVerificationResult(BaseModel):
    document_id: str
    against_id: str
    against_filename: str
    against_file_type: str
    verdict: Literal["MATCH", "MISMATCH"]
    mismatch_count: int
    fields: list[CrossFieldCheck]
    line_items: list[CrossLineItemCheck]
