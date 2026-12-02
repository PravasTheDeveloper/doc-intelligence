from __future__ import annotations

import csv
from pathlib import Path

import openpyxl
import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas

from app.config import MAX_UPLOAD_BYTES
from app.parser import (
    DocumentParseError,
    IntakeValidationError,
    extract_document_text,
    validate_upload_metadata,
)


def test_intake_validation_accepts_supported_and_rejects_others() -> None:
    assert validate_upload_metadata("invoice.pdf", 1024) == "PDF"
    assert validate_upload_metadata("receipt.jpeg", 1024) == "JPG"
    assert validate_upload_metadata("scan.tif", 1024) == "TIFF"
    assert validate_upload_metadata("sheet.xlsx", 1024) == "XLSX"
    assert validate_upload_metadata("old.xls", 1024) == "XLS"
    assert validate_upload_metadata("rows.csv", 1024) == "CSV"

    with pytest.raises(IntakeValidationError):
        validate_upload_metadata("notes.txt", 1024)

    with pytest.raises(IntakeValidationError):
        validate_upload_metadata("empty.pdf", 0)

    with pytest.raises(IntakeValidationError):
        validate_upload_metadata("huge.pdf", MAX_UPLOAD_BYTES + 1)


def test_digital_multipage_pdf_extraction(tmp_path: Path) -> None:
    pdf_path = tmp_path / "multipage.pdf"
    c = canvas.Canvas(str(pdf_path))
    c.drawString(72, 750, "Northstar Medical Supplies Ltd.")
    c.drawString(72, 730, "Invoice Number: INV-9001")
    c.showPage()
    c.drawString(72, 750, "Total: 450.00 USD")
    c.save()

    parsed = extract_document_text(pdf_path, "PDF")
    assert parsed.unit_count == 2
    assert parsed.used_ocr is False
    assert "INV-9001" in parsed.raw_text
    assert "Page 2" in parsed.raw_text
    assert "450.00 USD" in parsed.raw_text


def test_image_ocr_with_poor_quality_preprocessing(tmp_path: Path) -> None:
    img_path = tmp_path / "poor_scan.png"
    # Low-contrast gray background with darker gray text to exercise preprocessing.
    img = Image.new("RGB", (700, 260), color=(215, 215, 215))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=28)
    draw.text((30, 40), "INVOICE NO: INV-7722", fill=(95, 95, 95), font=font)
    draw.text((30, 100), "SUPPLIER: CARE LABS", fill=(95, 95, 95), font=font)
    draw.text((30, 160), "TOTAL: 320.00 USD", fill=(95, 95, 95), font=font)
    img.save(img_path)

    parsed = extract_document_text(img_path, "PNG")
    assert parsed.used_ocr is True
    upper = parsed.raw_text.upper()
    assert "7722" in upper
    assert "320.00" in upper


def test_scanned_pdf_ocr_extraction(tmp_path: Path) -> None:
    img_path = tmp_path / "scan_page.png"
    img = Image.new("RGB", (800, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=30)
    draw.text((40, 50), "INVOICE NUMBER: SCAN-104", fill=(0, 0, 0), font=font)
    draw.text((40, 120), "TOTAL AMOUNT: 512.50 USD", fill=(0, 0, 0), font=font)
    img.save(img_path)

    pdf_path = tmp_path / "scanned.pdf"
    c = canvas.Canvas(str(pdf_path))
    c.drawImage(str(img_path), 40, 500, width=500, height=190)
    c.save()

    parsed = extract_document_text(pdf_path, "PDF")
    assert parsed.used_ocr is True
    assert "SCAN-104" in parsed.raw_text.upper()


def test_multisheet_excel_extraction(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "multisheet.xlsx"
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Summary"
    ws1.append(["Invoice Number", "INV-5510"])
    ws1.append(["Supplier", "Apex Medical"])
    ws2 = wb.create_sheet("LineItems")
    ws2.append(["Description", "Quantity", "Unit Price", "Amount"])
    ws2.append(["Surgical Mask Box", 4, 25.0, 100.0])
    wb.save(xlsx_path)

    parsed = extract_document_text(xlsx_path, "XLSX")
    assert parsed.unit_count == 2
    assert "Sheet: Summary" in parsed.raw_text
    assert "Sheet: LineItems" in parsed.raw_text
    assert "Surgical Mask Box" in parsed.raw_text


def test_csv_extraction(tmp_path: Path) -> None:
    csv_path = tmp_path / "invoice.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Invoice Number", "CSV-300"])
        writer.writerow(["Total", "199.95"])

    parsed = extract_document_text(csv_path, "CSV")
    assert "CSV-300" in parsed.raw_text
    assert "199.95" in parsed.raw_text


def test_corrupted_pdf_and_image_fail_cleanly(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupted.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nnot-a-valid-pdf-stream")
    with pytest.raises(DocumentParseError):
        extract_document_text(bad_pdf, "PDF")

    bad_img = tmp_path / "corrupted.jpg"
    bad_img.write_bytes(b"\xff\xd8\xff\xe0corrupted-bytes")
    with pytest.raises(DocumentParseError):
        extract_document_text(bad_img, "JPG")
