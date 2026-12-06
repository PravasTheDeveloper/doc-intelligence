# Video Walkthrough Script (about 5 minutes)

**Flow:** Upload → Processing → Extracted JSON → Validation error → Manual correction → Cross-verification → Large PDF split → Search → Tests & evaluation

All files used are in [`data/demo/`](../data/demo/README.md). Start both servers (see README) and begin with an empty demo account.

---

## 0:00 – 0:30 | Introduction & Login
- **Screen:** `http://localhost:3000` → **Log in** → **Try the demo account**.
- **Say:** "This is Doc Intelligence: it reads invoices from PDFs, scans, photos, Excel and CSV files, extracts the fields with GPT-5.4 nano, checks them, and flags anything that needs a person to review."

## 0:30 – 1:15 | Upload & Background Processing
- **Screen:** **Upload** → select every file in `data/demo/`.
- **Say:** "Unsupported files like this `.txt` are rejected before upload. The rest upload with a progress bar, are queued, and processed in the background — status moves from Queued to Processing to Done."
- **Point out:** `07_corrupted_file.pdf` ends as **FAILED** with a clear reason, without blocking the others.

## 1:15 – 2:00 | Extracted Fields & Validation
- **Screen:** Open `01_invoice_INV-2101.pdf` (fields, confidence, `llm` label, raw text, history). Then open `09_invoice_math_error_INV-3301.pdf`.
- **Say:** "Each field has a confidence score; anything not on the document stays empty instead of being invented. This invoice's maths is wrong — 300 plus 30 printed as 350 — so it's flagged for review."

## 2:00 – 2:40 | Manual Correction & Audit Trail
- **Action:** On file 09 set *Total* to `330` → **Save**.
- **Say:** "The correction is logged with old value, new value, user and time, and validation re-runs: the error clears."

## 2:40 – 3:20 | Cross-Verification (PDF ↔ Excel)
- **Screen:** Open `03_..._WRONG_AMOUNTS.xlsx`.
- **Say:** "This Excel export carries the same invoice number as the PDF, so they're compared automatically, field by field and line by line. Every difference is shown in red and the document is flagged." Then show `02_..._MATCHING.xlsx` → **MATCH**.

## 3:20 – 3:50 | Large Multi-Invoice PDFs
- **Screen:** Open `10_batch_3_invoices_6_pages.pdf` → *Invoices found in this file (3)* → click INV-C3.
- **Say:** "Batch PDFs are split wherever the invoice number changes; each invoice is extracted and checked on its own. In the evaluation, a 1,000-page PDF with 500 invoices split correctly in about 3 seconds."

## 3:50 – 4:20 | Search & Reprocess
- **Screen:** **Documents** → search `thermometer`; tick **Semantic search** → `medical gloves`. Open `07_corrupted_file.pdf` → **Reprocess**.
- **Say:** "Keyword search covers the full text; semantic search finds invoices by meaning. Each account sees only its own documents."

## 4:20 – 5:00 | Tests & Evaluation
- **Screen:** `docs/TEST_RESULTS.md` (76 passing tests) and `docs/EVALUATION.md`.
- **Say:** "On 20 labeled documents, field accuracy is 99.4% with local rules and 100% with GPT-5.4 nano; the only failure is the deliberately corrupted file. Thanks for watching."
