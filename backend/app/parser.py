from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
import pypdf
import pytesseract
import xlrd
from PIL import Image, ImageFilter, ImageOps, ImageSequence

from .config import ACCEPTED_EXTENSIONS, MAX_UPLOAD_BYTES, get_settings


class IntakeValidationError(ValueError):
    """Raised when an uploaded file fails type or size validation."""


class DocumentParseError(RuntimeError):
    """Raised when a file cannot be parsed or decoded."""


@dataclass
class ParsedDocument:
    raw_text: str
    file_type: str
    unit_count: int  # pages for PDF/TIFF, sheets for Excel, 1 for image/CSV
    used_ocr: bool
    rows: list[list[str]] = field(default_factory=list)
    # Text of each PDF page that was read (1:1 with pages), used to split multi-invoice PDFs.
    pages: list[str] = field(default_factory=list)


def validate_upload_metadata(filename: str | None, size_bytes: int) -> str:
    if not filename or not filename.strip():
        raise IntakeValidationError("Filename is required.")

    ext = Path(filename).suffix.lower()
    file_type = ACCEPTED_EXTENSIONS.get(ext)
    if file_type is None:
        supported = "PDF, JPG, PNG, TIFF, XLSX, XLS, CSV"
        raise IntakeValidationError(
            f"Unsupported file type for '{filename}'. Accepted types: {supported}."
        )

    if size_bytes <= 0:
        raise IntakeValidationError(f"File '{filename}' is empty (0 bytes).")

    if size_bytes > MAX_UPLOAD_BYTES:
        raise IntakeValidationError(
            f"File '{filename}' exceeds the 20 MB maximum upload limit."
        )

    return file_type


def _configure_tesseract() -> None:
    settings = get_settings()
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd


def _otsu_threshold(gray_img: Image.Image) -> int:
    histogram = gray_img.histogram()
    total = sum(histogram)
    if total == 0:
        return 128

    sum_all = sum(i * histogram[i] for i in range(256))
    sum_bg = 0
    weight_bg = 0
    max_variance = -1.0
    threshold = 128

    for t in range(256):
        weight_bg += histogram[t]
        if weight_bg == 0:
            continue
        weight_fg = total - weight_bg
        if weight_fg == 0:
            break

        sum_bg += t * histogram[t]
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_all - sum_bg) / weight_fg
        variance = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2
        if variance > max_variance:
            max_variance = variance
            threshold = t

    return threshold


def preprocess_image_for_ocr(img: Image.Image) -> Image.Image:
    """Grayscale, upscale low-res scans, denoise, autocontrast, and binarize."""
    gray = ImageOps.grayscale(img)
    width, height = gray.size
    if min(width, height) < 1200:
        scale = 2
        gray = gray.resize(
            (width * scale, height * scale), Image.Resampling.BICUBIC
        )

    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = gray.filter(ImageFilter.MedianFilter(size=3))
    threshold = _otsu_threshold(gray)
    binary = gray.point(lambda px: 255 if px > threshold else 0, mode="1")
    return binary.convert("L")


def _ocr_pil_image(img: Image.Image) -> str:
    _configure_tesseract()
    processed = preprocess_image_for_ocr(img)
    text = pytesseract.image_to_string(processed, lang="eng", config="--psm 6")
    if len(text.strip()) < 10:
        # Fallback to grayscale autocontrast without hard threshold if scan is very faint.
        gray = ImageOps.autocontrast(ImageOps.grayscale(img))
        alt_text = pytesseract.image_to_string(gray, lang="eng", config="--psm 6")
        if len(alt_text.strip()) > len(text.strip()):
            text = alt_text
    return text.strip()


def parse_page_range(page_range: str | None) -> tuple[int, int] | None:
    """'3-5' -> (3, 5), '7' -> (7, 7); 1-based and inclusive."""
    if not page_range:
        return None
    start, _, end = page_range.partition("-")
    return int(start), int(end or start)


def _parse_pdf(path: Path, page_range: tuple[int, int] | None = None) -> ParsedDocument:
    try:
        reader = pypdf.PdfReader(str(path), strict=False)
        page_count = len(reader.pages)
    except Exception as exc:
        raise DocumentParseError(
            f"Unable to open PDF '{path.name}': {exc}"
        ) from exc

    try:
        if page_count == 0:
            raise DocumentParseError(f"PDF '{path.name}' contains 0 pages.")

        page_texts: list[str] = []
        per_page: list[str] = []
        used_ocr = False

        first, last = page_range or (1, page_count)
        if first < 1 or last > page_count or first > last:
            raise DocumentParseError(
                f"Page range {first}-{last} is outside '{path.name}' ({page_count} pages)."
            )

        for page_index in range(first - 1, last):
            page = reader.pages[page_index]
            text = (page.extract_text() or "").strip()

            if len(text) < 25:
                # Scanned or image-only PDF page -> extract embedded images & run OCR.
                ocr_chunks: list[str] = []
                for image_file in page.images:
                    with Image.open(io.BytesIO(image_file.data)) as img:
                        ocr_text = _ocr_pil_image(img.copy())
                        if ocr_text:
                            ocr_chunks.append(ocr_text)
                if ocr_chunks:
                    used_ocr = True
                    text = "\n".join(ocr_chunks)

            per_page.append(text)
            if text:
                page_texts.append(f"--- Page {page_index + 1} ---\n{text}")

        combined = "\n\n".join(page_texts).strip()
        if not combined:
            raise DocumentParseError(
                f"No extractable text found in PDF '{path.name}'."
            )

        return ParsedDocument(
            raw_text=combined,
            file_type="PDF",
            unit_count=last - first + 1,
            used_ocr=used_ocr,
            pages=per_page,
        )
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(
            f"Corrupted or unreadable PDF '{path.name}': {exc}"
        ) from exc


def _parse_image(path: Path, file_type: str) -> ParsedDocument:
    try:
        with Image.open(path) as img:
            img.load()
            frame_texts: list[str] = []
            frame_count = 0
            for idx, frame in enumerate(ImageSequence.Iterator(img), start=1):
                frame_count = idx
                text = _ocr_pil_image(frame.copy())
                if text:
                    if file_type == "TIFF":
                        frame_texts.append(f"--- Page {idx} ---\n{text}")
                    else:
                        frame_texts.append(text)
    except Exception as exc:
        raise DocumentParseError(
            f"Unable to decode image '{path.name}': {exc}"
        ) from exc

    combined = "\n\n".join(frame_texts).strip()
    if not combined:
        raise DocumentParseError(
            f"OCR did not detect readable text in '{path.name}'."
        )

    return ParsedDocument(
        raw_text=combined,
        file_type=file_type,
        unit_count=max(frame_count, 1),
        used_ocr=True,
    )


def _format_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_xlsx(path: Path) -> ParsedDocument:
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    except Exception as exc:
        raise DocumentParseError(
            f"Unable to open Excel workbook '{path.name}': {exc}"
        ) from exc

    try:
        sections: list[str] = []
        all_rows: list[list[str]] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            sheet_lines: list[str] = [f"--- Sheet: {sheet_name} ---"]
            for row in ws.iter_rows(values_only=True):
                cells = [_format_cell(c) for c in row]
                if any(cells):
                    while cells and cells[-1] == "":
                        cells.pop()
                    all_rows.append(cells)
                    sheet_lines.append(" | ".join(cells))
            if len(sheet_lines) > 1:
                sections.append("\n".join(sheet_lines))

        combined = "\n\n".join(sections).strip()
        if not combined:
            raise DocumentParseError(
                f"Excel workbook '{path.name}' contains no readable rows."
            )

        return ParsedDocument(
            raw_text=combined,
            file_type="XLSX",
            unit_count=len(wb.sheetnames),
            used_ocr=False,
            rows=all_rows,
        )
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(
            f"Corrupted Excel workbook '{path.name}': {exc}"
        ) from exc
    finally:
        wb.close()


def _parse_xls(path: Path) -> ParsedDocument:
    try:
        book = xlrd.open_workbook(str(path))
    except Exception as exc:
        raise DocumentParseError(
            f"Unable to open legacy Excel workbook '{path.name}': {exc}"
        ) from exc

    sections: list[str] = []
    all_rows: list[list[str]] = []
    for sheet in book.sheets():
        sheet_lines: list[str] = [f"--- Sheet: {sheet.name} ---"]
        for row_idx in range(sheet.nrows):
            cells = [_format_cell(v) for v in sheet.row_values(row_idx)]
            if any(cells):
                while cells and cells[-1] == "":
                    cells.pop()
                all_rows.append(cells)
                sheet_lines.append(" | ".join(cells))
        if len(sheet_lines) > 1:
            sections.append("\n".join(sheet_lines))

    combined = "\n\n".join(sections).strip()
    if not combined:
        raise DocumentParseError(
            f"Excel workbook '{path.name}' contains no readable rows."
        )

    return ParsedDocument(
        raw_text=combined,
        file_type="XLS",
        unit_count=book.nsheets,
        used_ocr=False,
        rows=all_rows,
    )


def _parse_csv(path: Path) -> ParsedDocument:
    raw_bytes = path.read_bytes()
    if b"\x00" in raw_bytes:
        raise DocumentParseError(
            f"CSV file '{path.name}' appears to be binary or corrupted."
        )

    decoded: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise DocumentParseError(f"Unable to decode CSV file '{path.name}'.")

    lines: list[str] = []
    all_rows: list[list[str]] = []
    reader = csv.reader(io.StringIO(decoded))
    for row in reader:
        cells = [cell.strip() for cell in row]
        if any(cells):
            all_rows.append(cells)
            lines.append(" | ".join(cells))

    combined = "\n".join(lines).strip()
    if not combined:
        raise DocumentParseError(f"CSV file '{path.name}' contains no rows.")

    return ParsedDocument(
        raw_text=combined,
        file_type="CSV",
        unit_count=1,
        used_ocr=False,
        rows=all_rows,
    )


def extract_document_text(
    path: Path, file_type: str, page_range: str | None = None
) -> ParsedDocument:
    """Extract text. page_range ('3-5') limits a PDF to those pages (used for split invoices)."""
    if not path.exists():
        raise DocumentParseError(f"File '{path.name}' not found on disk.")

    normalized = file_type.upper()
    if normalized == "PDF":
        return _parse_pdf(path, parse_page_range(page_range))
    if normalized in ("JPG", "PNG", "TIFF"):
        return _parse_image(path, normalized)
    if normalized == "XLSX":
        return _parse_xlsx(path)
    if normalized == "XLS":
        return _parse_xls(path)
    if normalized == "CSV":
        return _parse_csv(path)

    raise DocumentParseError(f"Unsupported file type '{file_type}'.")
