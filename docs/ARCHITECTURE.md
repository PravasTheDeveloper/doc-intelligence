# Architecture — Doc Intelligence

## System Diagram

```mermaid
flowchart LR
    Client["Client / Next.js Frontend"] -->|"Bearer Token + REST/Multipart"| Auth["Auth Guard & Router (/api/auth/*)"]
    Client -->|"Upload / List / Search / Patch / Reprocess"| API["FastAPI Documents Router (/api/documents/*)"]

    API -->|"Validate type & <= 20 MB"| Intake["File Intake & Disk Storage"]
    Intake -->|"Insert QUEUED + queue task"| BG["Background Pipeline Worker"]

    BG -->|"Digital PDF / Scanned PDF / Image / Excel / CSV"| Parser["Multi-Format Parser & Image Preprocessor"]
    Parser -->|"Preprocessed grayscale + Otsu threshold"| OCR["Tesseract OCR (eng)"]
    OCR -->|"Normalized raw_text"| Splitter["Invoice Splitter (multi-invoice PDFs)"]
    Parser -->|"Per-page text"| Splitter
    Splitter -->|"One text per invoice (parallel)"| Extractor["Invoice Extractor (GPT-5.4 nano or Local Fallback)"]

    Extractor -->|"Structured JSON + confidence"| Validator["Validation Engine (6 Rules)"]
    Validator -->|"Same invoice number"| Cross["Cross-Verification (PDF↔PDF, PDF↔Excel)"]
    Cross --> Validator
    Validator -->|"Errors / Warnings / needs_review"| DB[("SQLite Database")]
    Extractor -->|"Optional embeddings"| DB

    API -->|"Keyword or Cosine Similarity"| Search["Search Engine"]
    Search --> DB
    API -->|"Read / Patch Corrections"| DB
```

## Components

1. **Auth Layer (`backend/app/auth.py`):** Handles user signup/login (`PBKDF2-HMAC-SHA256` salted password hashes + HMAC-SHA256 signed Bearer tokens), seeds `demo@docintelligence.com`, and enforces `401 Unauthorized` on all `/api/documents/*` endpoints.
2. **Intake & Disk Storage (`backend/app/documents.py`, `backend/app/parser.py`):** Validates uploaded files against the allowed extensions (`PDF, JPG, PNG, TIFF, XLSX, XLS, CSV`) and the 20 MB per-file limit, writes raw bytes to `storage/uploads/`, creates a `QUEUED` database record, and returns HTTP `202` immediately.
3. **Background Pipeline (`backend/app/pipeline.py`):** Transitions documents `QUEUED` → `PROCESSING` → `DONE` (or `FAILED`), appending timestamped entries to `processing_history` at each step. Any unexpected error (parse, model, database) marks the document `FAILED` with the reason instead of leaving it stuck in `PROCESSING`; `POST /reprocess` retries it.
3a. **Invoice Splitter (`backend/app/splitter.py`):** A multi-page PDF is split wherever the invoice number changes from one page to the next; pages without a number (continuation pages, cover sheets) stay with the current invoice. Each invoice becomes a child document (`parent_id`, `page_range`) that is extracted, validated, searched and corrected on its own. Invoices are extracted in parallel (4 workers when the model is used). Measured: a 1,000-page PDF with 500 invoices is parsed and split in about 3 s and fully extracted with local rules in under 2 s more (see `EVALUATION.md`). Text sent to the model is capped at 12,000 characters (start + end of the invoice, so the totals are kept).
4. **Multi-Format Parser & OCR (`backend/app/parser.py`):**
   - Digital PDFs: extracts text per page via `pypdf`.
   - Scanned PDFs & images (`JPG`, `PNG`, `TIFF`): applies grayscale conversion, 2x upscaling for low-resolution scans, autocontrast, median denoising, and Otsu thresholding before running English `Tesseract OCR`.
   - Excel (`XLSX`, `XLS`) & `CSV`: iterates all sheets/rows and normalizes cells into a common text/table representation.
5. **AI Extractor (`backend/app/extractor.py`):** Produces the structured invoice JSON (`invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, `line_items[]`) plus `0.0–1.0` per-field confidence scores. Uses OpenAI-compatible `/chat/completions` when `OPENAI_API_KEY` is set, and falls back to local pattern/table heuristics otherwise.
6. **Validation Engine (`backend/app/validator.py`):** Evaluates required fields, arithmetic consistency (`subtotal + tax = total` within `0.01`; line-item sum = `subtotal`), duplicate detection (`supplier_name + invoice_number`), date sanity (non-future), and currency presence/consistency. Any issue sets `needs_review = true`.
6a. **Cross-Verification (`backend/app/crossverify.py`):** Documents of the same user carrying the same (normalized) invoice number — e.g. a PDF and its Excel export, or two PDF copies — are compared field by field and line by line (fuzzy description matching, 0.01 amount tolerance). Differences in amounts, dates, number or currency are errors; name differences are warnings. Results appear as validation issues and through `GET /api/documents/{id}/cross-verify[?against=]`.
6b. **Per-user isolation:** every list, search, detail, correction, reprocess and cross-verification query is filtered by the logged-in user; another user's document returns `404`.
7. **Search & Corrections (`backend/app/search.py`, `backend/app/documents.py`):** Supports keyword search and semantic similarity search (OpenAI embeddings or local token/3-gram cosine similarity), plus `PATCH` field edits logged in `corrections` with automatic re-validation.

## Data Flow

1. Client calls `POST /api/documents/upload` with multipart `files` and Bearer token.
2. Server validates extensions/sizes, saves files, inserts `QUEUED` rows, and schedules `process_document_job`.
3. Client polls `GET /api/documents/{id}/status` (`{ status, progress }`).
4. Worker extracts text (`raw_text`); if a PDF holds several invoices it creates one child document per invoice and processes each the same way. It runs AI/fallback extraction, validates rules, stores `extracted_data` and `validation_errors`, and marks `DONE` (`100%`) or `FAILED` (`needs_review = true`).
5. Client fetches `GET /api/documents/{id}`, optionally submits `PATCH /api/documents/{id}` corrections (creating `corrections` rows and re-validating), or retries failed jobs via `POST /api/documents/{id}/reprocess`.
