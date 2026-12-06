# Demo files — how to use Doc Intelligence

Upload these files in order. Each one shows a different part of the system.
Log in at http://localhost:3000 with `demo@docintelligence.com` / `demo12345`.

| File | What it shows | Expected result |
|---|---|---|
| `01_invoice_INV-2101.pdf` | Digital PDF, text read directly | **DONE**, all fields correct, no warnings |
| `02_invoice_INV-2101_excel_copy_MATCHING.xlsx` | Excel export of the same invoice | **DONE**. Cross-verification against file 01: **MATCH**. Also a *duplicate invoice* warning, because INV-2101 is now stored twice |
| `03_invoice_INV-2101_excel_copy_WRONG_AMOUNTS.xlsx` | Excel copy where the courier price, subtotal, tax and total were changed | **DONE**, **Needs review**. Cross-verification: **MISMATCH, 4 differences** (subtotal, tax, total, one line item) |
| `04_scanned_invoice_INV-2108.pdf` | Scanned PDF (image only), read with OCR | **DONE**, total 742.50 USD |
| `05_blurry_photo_INV-2119.png` | Low-quality photo, OCR after image cleanup | **DONE**, total 665.50 USD |
| `06_invoice_INV-2116.csv` | CSV file | **DONE**, total 371.80 USD |
| `07_corrupted_file.pdf` | Broken PDF | **FAILED** with a clear error and a **Reprocess** button. Other uploads are unaffected |
| `08_not_supported.txt` | Unsupported file type | Rejected on the Upload page before it is sent |
| `09_invoice_math_error_INV-3301.pdf` | Invoice whose own maths is wrong (300 + 30 printed as 350) | **DONE**, **Needs review**, error: subtotal + tax does not equal total |
| `10_batch_3_invoices_6_pages.pdf` | One PDF holding 3 invoices (INV-A1 pages 1-2, INV-B2 page 3, INV-C3 pages 4-6) — a small version of a 1,000-page batch | **DONE**, split into 3 invoices (110, 220, 330 USD), each its own document |

## Walkthrough

1. **Upload** → *Select files* → pick all files in this folder (or drag them in). Watch each go *Uploading %* → *Processing %* → **DONE**.
2. **Dashboard**: totals for processed, needs review and failed documents.
3. **Documents** → open `01_invoice_INV-2101.pdf`. The label next to *Extracted invoice fields* says `llm` (GPT-5.4 nano) or `local_fallback` (rule-based, when no API key is set). Each field shows a confidence score.
4. Open `03_..._WRONG_AMOUNTS.xlsx` → **Cross-verification** shows the PDF and the matching Excel side by side, with each disagreement in red.
5. **Correct a value**: in file 03 change *Tax* to `43.5` and *Total* to `478.5`, then **Save**. The change appears in the *Corrections log* and the checks re-run (the line-item and subtotal differences remain until those are fixed too).
6. Open `09_invoice_math_error_INV-3301.pdf` → the validation error explains the arithmetic mismatch. Set *Total* to `330` and **Save** → the error clears.
7. **Compare any two documents**: on a document's *Cross-verification* section, pick another file in the dropdown and click **Compare**.
8. **Search** (Documents page): type `thermometer` (finds words inside the invoice text), or tick **Semantic search** and type `medical gloves` (finds invoices by meaning).
9. Open `07_corrupted_file.pdf` → the error message and **Reprocess** button.
10. Open `10_batch_3_invoices_6_pages.pdf` → *Invoices found in this file (3)* lists each invoice with its pages. Click one to see its own fields; it links back to the original file.

To start over with an empty account, ask for the database to be cleared (only the demo account is kept).
