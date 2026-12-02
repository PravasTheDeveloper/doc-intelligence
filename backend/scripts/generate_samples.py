from __future__ import annotations

import csv
import json
import random
from pathlib import Path
from typing import Any

import openpyxl
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT_DIR / "data"
SAMPLES_DIR = DATA_DIR / "samples"
GROUND_TRUTH_PATH = DATA_DIR / "ground_truth.json"

SUPPLIERS = [
    "Northstar Medical Supplies Ltd.",
    "Greenfield Logistics Co.",
    "Apex Diagnostic Labs",
    "CareLine Pharma Distributors",
    "Harbor Surgical Equipment",
    "Summit Sterile Packaging",
    "Horizon Clinic Services",
    "Beacon Health Technologies",
]

CUSTOMERS = [
    "Care Guide Clinic",
    "Care Guide Operations",
    "Metro General Hospital",
    "Eastside Health Center",
]

ITEMS_CATALOG = [
    ("Sterile Examination Gloves", 24.0),
    ("Digital Infrared Thermometer", 85.0),
    ("Pulse Oximeter Unit", 120.0),
    ("Cold-Chain Courier Delivery", 90.0),
    ("Diagnostic Reagent Kit", 145.0),
    ("Surgical Mask Pack", 18.0),
]


def _make_record(idx: int, currency: str = "USD") -> dict[str, Any]:
    supplier = SUPPLIERS[idx % len(SUPPLIERS)]
    customer = CUSTOMERS[idx % len(CUSTOMERS)]
    inv_num = f"INV-{2100 + idx}"
    day = 10 + (idx % 18)
    inv_date = f"2026-11-{day:02d}"

    item_a, price_a = ITEMS_CATALOG[idx % len(ITEMS_CATALOG)]
    item_b, price_b = ITEMS_CATALOG[(idx + 2) % len(ITEMS_CATALOG)]
    qty_a = (idx % 4) + 2
    qty_b = (idx % 3) + 1
    amt_a = round(qty_a * price_a, 2)
    amt_b = round(qty_b * price_b, 2)
    subtotal = round(amt_a + amt_b, 2)
    tax = round(subtotal * 0.10, 2)
    total = round(subtotal + tax, 2)

    return {
        "invoice_number": inv_num,
        "invoice_date": inv_date,
        "supplier_name": supplier,
        "customer_name": customer,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "currency": currency,
        "line_items": [
            {
                "description": item_a,
                "quantity": float(qty_a),
                "unit_price": float(price_a),
                "amount": float(amt_a),
            },
            {
                "description": item_b,
                "quantity": float(qty_b),
                "unit_price": float(price_b),
                "amount": float(amt_b),
            },
        ],
    }


def _render_invoice_image(
    record: dict[str, Any],
    dest: Path,
    poor_quality: bool = False,
) -> None:
    if poor_quality:
        img = Image.new("RGB", (900, 560), color=(210, 210, 210))
        fg = (105, 105, 105)
    else:
        img = Image.new("RGB", (1100, 700), color=(255, 255, 255))
        fg = (15, 15, 15)

    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24 if poor_quality else 26)

    lines = [
        f"Supplier: {record['supplier_name']}",
        f"Invoice No: {record['invoice_number']}",
        f"Invoice Date: {record['invoice_date']}",
        f"Bill To: {record['customer_name']}",
        "",
        "Description | Qty | Unit Price | Amount",
    ]
    for item in record["line_items"]:
        lines.append(
            f"{item['description']} | {int(item['quantity'])} | "
            f"{item['unit_price']:.2f} | {item['amount']:.2f}"
        )
    lines.extend(
        [
            "",
            f"Subtotal: {record['subtotal']:.2f} {record['currency']}",
            f"Tax: {record['tax']:.2f} {record['currency']}",
            f"Total: {record['total']:.2f} {record['currency']}",
        ]
    )

    y = 30
    for line in lines:
        if line:
            draw.text((36, y), line, fill=fg, font=font)
        y += 38 if poor_quality else 44

    if poor_quality:
        rng = random.Random(42)
        pixels = img.load()
        for _ in range(3500):
            nx = rng.randint(0, img.width - 1)
            ny = rng.randint(0, img.height - 1)
            shade = rng.randint(150, 235)
            pixels[nx, ny] = (shade, shade, shade)

    img.save(dest)


def _write_digital_pdf(
    record: dict[str, Any], dest: Path, multipage: bool = False
) -> None:
    c = canvas.Canvas(str(dest))
    c.setFont("Helvetica", 11)
    y = 770
    c.drawString(54, y, f"Supplier: {record['supplier_name']}")
    y -= 20
    c.drawString(54, y, f"Invoice No: {record['invoice_number']}")
    y -= 20
    c.drawString(54, y, f"Invoice Date: {record['invoice_date']}")
    y -= 20
    c.drawString(54, y, f"Bill To: {record['customer_name']}")
    y -= 30

    if multipage:
        c.drawString(54, y, "Page 1: Header Summary")
        c.showPage()
        c.setFont("Helvetica", 11)
        y = 770

    c.drawString(54, y, "Description | Qty | Unit Price | Amount")
    y -= 20
    for item in record["line_items"]:
        c.drawString(
            54,
            y,
            f"{item['description']} | {int(item['quantity'])} | "
            f"{item['unit_price']:.2f} | {item['amount']:.2f}",
        )
        y -= 18

    y -= 14
    c.drawString(54, y, f"Subtotal: {record['subtotal']:.2f} {record['currency']}")
    y -= 18
    c.drawString(54, y, f"Tax: {record['tax']:.2f} {record['currency']}")
    y -= 18
    c.drawString(54, y, f"Total: {record['total']:.2f} {record['currency']}")
    c.save()


def _write_scanned_pdf(record: dict[str, Any], dest: Path, temp_img: Path) -> None:
    _render_invoice_image(record, temp_img, poor_quality=False)
    c = canvas.Canvas(str(dest))
    c.drawImage(str(temp_img), 36, 360, width=520, height=330)
    c.save()
    temp_img.unlink(missing_ok=True)


def _write_excel(
    record: dict[str, Any], dest: Path, two_sheets: bool = False
) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Invoice"
    ws.append(["Supplier", record["supplier_name"]])
    ws.append(["Invoice No", record["invoice_number"]])
    ws.append(["Invoice Date", record["invoice_date"]])
    ws.append(["Bill To", record["customer_name"]])
    ws.append(["Currency", record["currency"]])

    target_ws = wb.create_sheet("LineItems") if two_sheets else ws
    target_ws.append(["Description", "Quantity", "Unit Price", "Amount"])
    for item in record["line_items"]:
        target_ws.append(
            [
                item["description"],
                item["quantity"],
                item["unit_price"],
                item["amount"],
            ]
        )

    ws.append(["Subtotal", record["subtotal"]])
    ws.append(["Tax", record["tax"]])
    ws.append(["Total", record["total"]])
    wb.save(dest)


def _write_csv(record: dict[str, Any], dest: Path) -> None:
    with dest.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Supplier", record["supplier_name"]])
        writer.writerow(["Invoice No", record["invoice_number"]])
        writer.writerow(["Invoice Date", record["invoice_date"]])
        writer.writerow(["Bill To", record["customer_name"]])
        writer.writerow(["Currency", record["currency"]])
        writer.writerow(["Description", "Quantity", "Unit Price", "Amount"])
        for item in record["line_items"]:
            writer.writerow(
                [
                    item["description"],
                    item["quantity"],
                    item["unit_price"],
                    item["amount"],
                ]
            )
        writer.writerow(["Subtotal", record["subtotal"]])
        writer.writerow(["Tax", record["tax"]])
        writer.writerow(["Total", record["total"]])


def generate_dataset() -> list[dict[str, Any]]:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    for existing in SAMPLES_DIR.iterdir():
        if existing.is_file():
            existing.unlink()

    entries: list[dict[str, Any]] = []
    idx = 1

    # 1. 6 Digital PDFs (including 1 multi-page PDF)
    for i in range(6):
        rec = _make_record(idx)
        filename = f"invoice_digital_{i + 1:02d}.pdf"
        dest = SAMPLES_DIR / filename
        _write_digital_pdf(rec, dest, multipage=(i == 5))
        entries.append(
            {
                "filename": filename,
                "file_type": "PDF",
                "category": "digital_pdf",
                "expected_status": "DONE",
                "ground_truth": rec,
            }
        )
        idx += 1

    # 2. 4 Scanned-style PDFs
    for i in range(4):
        rec = _make_record(idx)
        filename = f"invoice_scanned_{i + 1:02d}.pdf"
        dest = SAMPLES_DIR / filename
        _write_scanned_pdf(rec, dest, SAMPLES_DIR / f"_tmp_scan_{i}.png")
        entries.append(
            {
                "filename": filename,
                "file_type": "PDF",
                "category": "scanned_pdf",
                "expected_status": "DONE",
                "ground_truth": rec,
            }
        )
        idx += 1

    # 3. 2 Invoice Images (1 PNG, 1 JPG)
    for ext, ftype in ((".png", "PNG"), (".jpg", "JPG")):
        rec = _make_record(idx)
        filename = f"invoice_image_{idx:02d}{ext}"
        dest = SAMPLES_DIR / filename
        _render_invoice_image(rec, dest, poor_quality=False)
        entries.append(
            {
                "filename": filename,
                "file_type": ftype,
                "category": "image",
                "expected_status": "DONE",
                "ground_truth": rec,
            }
        )
        idx += 1

    # 4. 3 Excel files (one with 2 sheets)
    for i in range(3):
        rec = _make_record(idx)
        filename = f"invoice_excel_{i + 1:02d}.xlsx"
        dest = SAMPLES_DIR / filename
        _write_excel(rec, dest, two_sheets=(i == 1))
        entries.append(
            {
                "filename": filename,
                "file_type": "XLSX",
                "category": "excel",
                "expected_status": "DONE",
                "ground_truth": rec,
            }
        )
        idx += 1

    # 5. 3 CSV files
    for i in range(3):
        rec = _make_record(idx)
        filename = f"invoice_csv_{i + 1:02d}.csv"
        dest = SAMPLES_DIR / filename
        _write_csv(rec, dest)
        entries.append(
            {
                "filename": filename,
                "file_type": "CSV",
                "category": "csv",
                "expected_status": "DONE",
                "ground_truth": rec,
            }
        )
        idx += 1

    # 6. 1 Deliberately corrupted PDF
    corrupt_name = "corrupted_invoice_19.pdf"
    (SAMPLES_DIR / corrupt_name).write_bytes(
        b"%PDF-1.4\n%%CORRUPTED-UNREADABLE-STREAM\n"
    )
    entries.append(
        {
            "filename": corrupt_name,
            "file_type": "PDF",
            "category": "corrupted_pdf",
            "expected_status": "FAILED",
            "ground_truth": None,
        }
    )

    # 7. 1 Poor-quality image (noisy + low contrast)
    poor_rec = _make_record(idx)
    poor_name = "poor_quality_scan_20.png"
    _render_invoice_image(poor_rec, SAMPLES_DIR / poor_name, poor_quality=True)
    entries.append(
        {
            "filename": poor_name,
            "file_type": "PNG",
            "category": "poor_quality_image",
            "expected_status": "DONE",
            "ground_truth": poor_rec,
        }
    )

    GROUND_TRUTH_PATH.write_text(
        json.dumps(entries, indent=2), encoding="utf-8"
    )
    return entries


if __name__ == "__main__":
    generated = generate_dataset()
    print(f"Generated {len(generated)} labeled samples in {SAMPLES_DIR}")
