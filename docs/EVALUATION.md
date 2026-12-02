# Evaluation Report — Doc Intelligence

Measured by running the real extraction, OCR, and validation pipeline across the labeled dataset.

## Run Details

- **Command used:** `cd backend && .\venv\Scripts\python.exe scripts/evaluate.py`
- **Dataset path:** `data/samples/` & `data/ground_truth.json`
- **Dataset size:** 20 documents (10 PDFs [6 digital, 4 scanned], 2 images [PNG, JPG], 3 Excel [.xlsx, one 2-sheet], 3 CSVs, 1 corrupted PDF, 1 poor-quality PNG)
- **Extraction mode:** `local_fallback`

## Overall Results

| Metric | Measured Value |
| :--- | :--- |
| Total documents evaluated | 20 |
| Completed (`DONE`) | 19 (95.0%) |
| Failed (`FAILED`) | 1 (5.0%) |
| Average processing time per document | 199.9 ms |

## Per-Field Extraction Accuracy (over 19 valid ground-truth documents)

| Field | Exact Matches | Total Evaluated | Accuracy |
| :--- | ---: | ---: | ---: |
| `invoice_number` | 19 | 19 | 100.0% |
| `invoice_date` | 19 | 19 | 100.0% |
| `supplier_name` | 19 | 19 | 100.0% |
| `customer_name` | 19 | 19 | 100.0% |
| `subtotal` | 19 | 19 | 100.0% |
| `tax` | 19 | 19 | 100.0% |
| `total` | 19 | 19 | 100.0% |
| `currency` | 19 | 19 | 100.0% |
| `line_items` | 18 | 19 | 94.7% |

## Average Processing Time by Document Type

| File Type | Count | Avg Time (ms) |
| :--- | ---: | ---: |
| `CSV` | 3 | 1.5 ms |
| `JPG` | 1 | 534.2 ms |
| `PDF` | 11 | 221.4 ms |
| `PNG` | 2 | 502.7 ms |
| `XLSX` | 3 | 5.9 ms |

## Failure Breakdown by Cause

| Cause | Count | Share of Failures |
| :--- | ---: | ---: |
| Corrupted / unreadable PDF stream | 1 | 100.0% |

## Per-Document Run Log

| File | Type | Category | Status | Time (ms) | Field Match | Notes |
| :--- | :--- | :--- | :--- | ---: | :---: | :--- |
| `invoice_digital_01.pdf` | PDF | digital_pdf | `DONE` | 18.1 | 9/9 | 0 validation issue(s) |
| `invoice_digital_02.pdf` | PDF | digital_pdf | `DONE` | 3.8 | 9/9 | 0 validation issue(s) |
| `invoice_digital_03.pdf` | PDF | digital_pdf | `DONE` | 4.6 | 9/9 | 0 validation issue(s) |
| `invoice_digital_04.pdf` | PDF | digital_pdf | `DONE` | 3.3 | 9/9 | 0 validation issue(s) |
| `invoice_digital_05.pdf` | PDF | digital_pdf | `DONE` | 3.1 | 9/9 | 0 validation issue(s) |
| `invoice_digital_06.pdf` | PDF | digital_pdf | `DONE` | 4.9 | 9/9 | 0 validation issue(s) |
| `invoice_scanned_01.pdf` | PDF | scanned_pdf | `DONE` | 727.5 | 9/9 | 0 validation issue(s) |
| `invoice_scanned_02.pdf` | PDF | scanned_pdf | `DONE` | 579.7 | 9/9 | 0 validation issue(s) |
| `invoice_scanned_03.pdf` | PDF | scanned_pdf | `DONE` | 549.3 | 9/9 | 0 validation issue(s) |
| `invoice_scanned_04.pdf` | PDF | scanned_pdf | `DONE` | 541.2 | 9/9 | 0 validation issue(s) |
| `invoice_image_11.png` | PNG | image | `DONE` | 540.9 | 9/9 | 0 validation issue(s) |
| `invoice_image_12.jpg` | JPG | image | `DONE` | 534.2 | 9/9 | 0 validation issue(s) |
| `invoice_excel_01.xlsx` | XLSX | excel | `DONE` | 6.7 | 9/9 | 0 validation issue(s) |
| `invoice_excel_02.xlsx` | XLSX | excel | `DONE` | 6.1 | 9/9 | 0 validation issue(s) |
| `invoice_excel_03.xlsx` | XLSX | excel | `DONE` | 4.9 | 9/9 | 0 validation issue(s) |
| `invoice_csv_01.csv` | CSV | csv | `DONE` | 1.9 | 9/9 | 0 validation issue(s) |
| `invoice_csv_02.csv` | CSV | csv | `DONE` | 1.4 | 9/9 | 0 validation issue(s) |
| `invoice_csv_03.csv` | CSV | csv | `DONE` | 1.3 | 9/9 | 0 validation issue(s) |
| `corrupted_invoice_19.pdf` | PDF | corrupted_pdf | `FAILED` | 0.4 | N/A | Unable to open PDF 'corrupted_invoice_19.pdf': Stream has ended unexpectedly |
| `poor_quality_scan_20.png` | PNG | poor_quality_image | `DONE` | 464.6 | 8/9 | 1 validation issue(s) |
