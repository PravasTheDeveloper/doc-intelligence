# Video Walkthrough Script (3–5 Minutes)

**Target length:** ~4 minutes  
**Flow covered:** Upload → Processing → Extracted JSON → Validation Error → Manual Correction → Search

---

## 0:00 – 0:35 | Introduction & Login
- **Screen:** Open the landing page (`http://localhost:3000`), scroll briefly through the hero preview and features, then click **Log in**.
- **Narration:** "Hi, this is Doc Intelligence, an AI-powered invoice and receipt extraction system built with Next.js and FastAPI. Let's sign in with the demo account to walk through uploading, OCR extraction, validation, manual corrections, and search."
- **Action:** Click **Try the demo account** (`demo@docintelligence.com`) → **Log in** → lands on `/dashboard`.

## 0:35 – 1:25 | Multi-Format Upload & Background Processing
- **Screen:** Click **Upload** to open `/upload` (or use `POST /api/documents/upload` in OpenAPI `/docs` when demonstrating the backend).
- **Narration:** "Doc Intelligence accepts PDFs, scanned images, Excel workbooks, and CSVs up to 20 MB, and immediately rejects unsupported formats. When we upload multiple files, the API returns `QUEUED` right away while OCR and extraction run in the background."
- **Action:** Upload a digital PDF (`invoice_digital_01.pdf`) and a scanned/image invoice (`poor_quality_scan_20.png`)—plus optionally show an `.exe` or `.txt` file rejected before upload. Watch status poll and move `QUEUED` → `PROCESSING` → `DONE`.

## 1:25 – 2:15 | Extracted JSON & Validation Errors
- **Screen:** Open the detail view (`/documents/[id]`) for the processed invoice and for `poor_quality_scan_20.png` (or `invoice_excel_02.xlsx` / a document with a validation mismatch).
- **Narration:** "In the document detail view, we see the normalized raw extracted text, processing history timeline, and structured JSON fields—invoice number, dates, supplier, customer, tax, totals, and line items—along with confidence scores. Notice how the validation engine automatically flags missing fields, arithmetic mismatches where `subtotal + tax != total` or line items don't sum to subtotal, duplicate invoices, future dates, and currency issues, setting `needs_review = true`."

## 2:15 – 3:05 | Manual Correction & Audit Trail
- **Screen:** On the detail page, edit the `Total` (or `Subtotal`) field.
- **Narration:** "The Save button stays disabled until a value actually changes. Let's fix the total and click Save. The backend logs an entry in the `corrections` table with the old value, new value, timestamp, and user ID, re-runs validation immediately, and updates the document status."
- **Action:** Edit `Total` → click **Save** → show `"Changes saved successfully."` and the cleared/updated validation state.

## 3:05 – 3:50 | Keyword & Semantic Search + Reprocess
- **Screen:** Navigate to **Documents** (`/documents`) and filter/search. Also show a `FAILED` corrupted PDF (`corrupted_invoice_19.pdf`) with its **Reprocess** button.
- **Narration:** "On the Documents page, we can filter by status or `Needs review only`, or run keyword and semantic searches across filenames, suppliers, invoice numbers, and extracted text. And if a file fails—like a corrupted PDF—it fails cleanly with a clear error message without blocking other uploads, and exposes a Reprocess action."

## 3:50 – 4:15 | Wrap-Up & Measured Evaluation
- **Screen:** Briefly show `docs/EVALUATION.md` and `pytest -v` output.
- **Narration:** "Everything is backed by automated tests covering parsing, OCR, all five validation rules, auth 401 checks, and every API endpoint, plus a 20-document labeled evaluation suite. Thanks for watching."
