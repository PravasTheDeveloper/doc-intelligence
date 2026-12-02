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
    OCR -->|"Normalized raw_text"| Extractor["Invoice Extractor (LLM or Local Fallback)"]
    Parser -->|"Normalized raw_text"| Extractor

    Extractor -->|"Structured JSON + confidence"| Validator["Validation Engine (5 Rules)"]
    Validator -->|"Errors / Warnings / needs_review"| DB[("SQLite Database")]
    Extractor -->|"Optional embeddings"| DB

    API -->|"Keyword or Cosine Similarity"| Search["Search Engine"]
    Search --> DB
    API -->|"Read / Patch Corrections"| DB
```

## Components

1. **Auth Layer (`backend/app/auth.py`):** Handles user signup/login (`PBKDF2-HMAC-SHA256` salted password hashes + HMAC-SHA256 signed Bearer tokens), seeds `demo@docintelligence.com`, and enforces `401 Unauthorized` on all `/api/documents/*` endpoints.
2. **Intake & Disk Storage (`backend/app/documents.py`, `backend/app/parser.py`):** Validates uploaded files against the allowed extensions (`PDF, JPG, PNG, TIFF, XLSX, XLS, CSV`) and the 20 MB per-file limit, writes raw bytes to `storage/uploads/`, creates a `QUEUED` database record, and returns HTTP `202` immediately.
3. **Background Pipeline (`backend/app/pipeline.py`):** Transitions documents `QUEUED` → `PROCESSING` → `DONE` (or `FAILED` on unrecoverable parse errors), appending timestamped entries to `processing_history` at each step.
4. **Multi-Format Parser & OCR (`backend/app/parser.py`):**
   - Digital PDFs: extracts text per page via `pypdf`.
   - Scanned PDFs & images (`JPG`, `PNG`, `TIFF`): applies grayscale conversion, 2x upscaling for low-resolution scans, autocontrast, median denoising, and Otsu thresholding before running English `Tesseract OCR`.
   - Excel (`XLSX`, `XLS`) & `CSV`: iterates all sheets/rows and normalizes cells into a common text/table representation.
5. **AI Extractor (`backend/app/extractor.py`):** Produces the structured invoice JSON (`invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, `line_items[]`) plus `0.0–1.0` per-field confidence scores. Uses OpenAI-compatible `/chat/completions` when `OPENAI_API_KEY` is set, and falls back to local pattern/table heuristics otherwise.
6. **Validation Engine (`backend/app/validator.py`):** Evaluates required fields, arithmetic consistency (`subtotal + tax = total` within `0.01`; line-item sum = `subtotal`), duplicate detection (`supplier_name + invoice_number`), date sanity (non-future), and currency presence/consistency. Any issue sets `needs_review = true`.
7. **Search & Corrections (`backend/app/search.py`, `backend/app/documents.py`):** Supports keyword search and semantic similarity search (OpenAI embeddings or local token/3-gram cosine similarity), plus `PATCH` field edits logged in `corrections` with automatic re-validation.

## Data Flow

1. Client calls `POST /api/documents/upload` with multipart `files` and Bearer token.
2. Server validates extensions/sizes, saves files, inserts `QUEUED` rows, and schedules `process_document_job`.
3. Client polls `GET /api/documents/{id}/status` (`{ status, progress }`).
4. Worker extracts text (`raw_text`), runs AI/fallback extraction, validates rules, stores `extracted_data` and `validation_errors`, and marks `DONE` (`100%`) or `FAILED` (`needs_review = true`).
5. Client fetches `GET /api/documents/{id}`, optionally submits `PATCH /api/documents/{id}` corrections (creating `corrections` rows and re-validating), or retries failed jobs via `POST /api/documents/{id}/reprocess`.
