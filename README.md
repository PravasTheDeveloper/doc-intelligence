# Doc Intelligence

AI-powered document intelligence system for processing business invoices and receipts across PDFs (digital and scanned), images (`JPG`, `PNG`, `TIFF`), Excel workbooks (`XLSX`, `XLS`), and `CSV` files—extracting structured fields, validating totals and business rules, and enabling keyword and semantic search.

Built for the Care Guide AI Engineer Assessment.

## Repository Structure

- `frontend/` — Next.js 16 + Tailwind CSS v4 frontend (landing page, auth, dashboard, upload, documents list, and document detail with inline corrections).
- `backend/` — FastAPI + SQLite backend API (`app/main.py`, parser/OCR, extractor, validator, search, background pipeline, and `pytest` suite).
- `data/` — Labeled evaluation dataset (`data/samples/`) and ground truth (`data/ground_truth.json`).
- `docs/` — Architecture, database schema, AI prompts & disclosure, evaluation metrics, and video walkthrough script.

## Architecture Summary

1. **Auth & Route Guard:** Salted `PBKDF2-HMAC-SHA256` passwords and HMAC-SHA256 Bearer tokens (`POST /api/auth/signup`, `POST /api/auth/login`) with a seeded demo account (`demo@docintelligence.com` / `demo12345`).
2. **Document Intake & Normalization:** Validates extensions (`PDF`, `JPG`, `PNG`, `TIFF`, `XLSX`, `XLS`, `CSV`) and 20 MB max size, stores files, and queues a background job (`QUEUED`).
3. **Large / Multi-Invoice PDFs:** A PDF holding several invoices (e.g. a 1,000-page batch) is split wherever the invoice number changes; each invoice becomes its own document (`parent_id`, `page_range`), extracted in parallel and shown under "Invoices found in this file". A failing invoice does not stop the others, and any processing error marks the document `FAILED` (never stuck) so it can be reprocessed.
3b. **Parsing & OCR:** Uses `pypdf` for digital PDFs, `Pillow` (grayscale, 2x upscale for small scans, autocontrast, median denoise, Otsu binarization) + `Tesseract OCR` for images and scanned PDFs, `openpyxl`/`xlrd` across all Excel sheets, and `csv` for CSVs.
4. **Extraction & Validation:** Extracts structured invoice JSON + `0–1` per-field confidence scores (`llm` when `OPENAI_API_KEY` is configured, `local_fallback` otherwise) and runs 6 groups of validation checks:
   - required fields (invoice number, date, supplier, total);
   - arithmetic: subtotal + tax = total, line items sum to subtotal, quantity × unit price = amount for each line, no invalid or negative amounts;
   - duplicate invoices (same supplier + number);
   - dates: a real `YYYY-MM-DD` date, not in the future, not implausibly old;
   - currency: present, a 3-letter code, matching the currency printed on the document;
   - cross-verification against other copies of the same invoice.

   Errors and warnings set `needs_review`.
5. **Cross-Verification (PDF ↔ PDF, PDF ↔ Excel/CSV/image):** Documents that carry the same invoice number are compared field by field (amounts within `0.01`, supplier names ignoring suffixes like `Ltd`) and line by line (line items paired by fuzzy description match to tolerate OCR noise). Disagreements are added as a `cross_verification` validation error and set `needs_review`. `GET /api/documents/{id}/cross-verify` returns the comparison; `?against={other_id}` compares any two of the user's documents.
6. **Per-User Data Isolation:** Every document endpoint only returns and modifies the signed-in user's documents; other users' documents respond `404`. Duplicate and cross-verification checks are also scoped to the user.
7. **Search & Corrections:** Keyword search across metadata + `raw_text`, semantic search (`openai_embeddings` when configured, `local_similarity_fallback` via token + 3-gram cosine similarity otherwise), manual `PATCH` corrections logged in `corrections`, and `FAILED` job reprocessing.

## Getting Started

### 1. Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| Python | 3.12+ (developed on 3.15) | Backend |
| Node.js | 20.9+ (required by Next.js 16) | Frontend, includes `npm` |
| Tesseract OCR | 5.x | Needed for images and scanned PDFs. Windows: install from the [UB Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki) (default path `C:\Program Files\Tesseract-OCR\tesseract.exe`). macOS: `brew install tesseract`. Ubuntu/Debian: `sudo apt install tesseract-ocr`. |

An OpenAI API key is **optional**; without it the app runs fully offline using local extraction and search.

### 2. Backend (FastAPI) — terminal 1

**Windows (PowerShell):**

```powershell
cd backend
py -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

**macOS / Linux:**

```bash
cd backend
python3 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
./venv/bin/python -m uvicorn app.main:app --reload
```

Then edit `backend/.env` if needed:

- `DOC_INTEL_TESSERACT_CMD` — path to the Tesseract executable. On macOS/Linux set it to `tesseract` (or the output of `which tesseract`).
- `OPENAI_API_KEY` — optional; enables LLM extraction and embedding search.
- `DOC_INTEL_AUTH_SECRET` — leave empty to auto-generate one.

The API runs at `http://127.0.0.1:8000` (interactive docs at `http://127.0.0.1:8000/docs`). The SQLite database and the demo account are created automatically on first start. Never commit `.env` or API keys.

### 3. Frontend (Next.js) — terminal 2

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The frontend talks to the backend at `http://127.0.0.1:8000` by default; to point it elsewhere, set `NEXT_PUBLIC_API_URL` in `frontend/.env.local`. The backend allows CORS from `http://localhost:3000` and `http://127.0.0.1:3000`.

For a production build instead of dev mode: `npm run build` then `npm run start`.

### 4. Log in and try it

Log in with the seeded demo account (`demo@docintelligence.com` / `demo12345`) or sign up. Each account only sees its own documents. Ready-made files for trying each feature are in [data/demo/](data/demo/README.md).

### Troubleshooting

- **Images / scanned PDFs fail with an OCR error:** Tesseract is not installed or `DOC_INTEL_TESSERACT_CMD` points to the wrong path.
- **Frontend shows network errors:** make sure the backend is running on port 8000 before using the frontend.
- **Port already in use:** start the backend with `--port 8001` and set `NEXT_PUBLIC_API_URL=http://127.0.0.1:8001` in `frontend/.env.local`.

## Active AI & Search Modes (Honest Disclosure)

- **Default (no API key in `backend/.env`):**
  - Extraction mode: **`local_fallback`** (regex + table/layout heuristics with `0.0–1.0` confidence scores).
  - Semantic search mode: **`local_similarity_fallback`** (token + character 3-gram cosine similarity).
- **When `OPENAI_API_KEY` is configured in `backend/.env`:**
  - Extraction mode switches to **`llm`**: `gpt-5.4-nano` by default (`OPENAI_MODEL`, with `OPENAI_REASONING_EFFORT` = `none`/`low`/`medium`/`high`/`xhigh`) via `/chat/completions` with a strict JSON schema, falling back to local rules on any API error. Note: OpenAI has deprecated `gpt-5.4-nano` (shutdown announced for April 1, 2027); switching models only needs a new `OPENAI_MODEL` value.
  - Semantic search switches to **`openai_embeddings`** (`/embeddings` vectors stored on `extracted_data`).

## Running Automated Tests

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -v
```

76 tests pass (see [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md)). Tests never call the paid API.

## Running the Labeled Dataset Evaluation

```powershell
cd backend
.\venv\Scripts\python.exe scripts/generate_samples.py
.\venv\Scripts\python.exe scripts/evaluate.py
```

This evaluates all 20 samples in `data/samples/` against `data/ground_truth.json` (local rules, and GPT-5.4 nano too when `OPENAI_API_KEY` is set; `--modes local` keeps it free) plus a 1,000-page / 500-invoice stress PDF, and writes the measured numbers to [docs/EVALUATION.md](docs/EVALUATION.md).

Latest results: 99.4% field accuracy with local rules, 100% with GPT-5.4 nano (19/19 documents processed, the corrupted file fails as expected); the 1,000-page PDF was split into all 500 invoices correctly.

## Security

- **Login tokens:** HMAC-SHA256-signed and expiring after 7 days. If `DOC_INTEL_AUTH_SECRET` is empty or a published placeholder, a random 64-character secret is generated once and kept in `backend/.auth_secret` (git-ignored), so tokens can never be forged with a value from this repository.
- **Passwords:** salted PBKDF2-HMAC-SHA256 (200,000 iterations), 8–128 characters.
- **Login protection:**
  - 5 wrong passwords for an account (from one address) lock it for 15 minutes (`429` + `Retry-After`); there is also a 50-per-address limit.
  - Sign-ups are limited to 10 per hour per address.
  - Unknown emails take as long as wrong passwords, so accounts cannot be discovered by timing.
- **Data isolation:** every document query is filtered by the logged-in user; other users' documents return `404`. All SQL uses bound parameters.
- **Uploads:**
  - Limits: 7 allowed types, 20 MB per file, 50 files per request.
  - Stored under a generated name in `storage/` (folder parts and unsafe characters removed); uploads are never served back or executed.
- **Corrections:** every value is checked before anything is stored (`app/fieldrules.py`). Rejected with `422`:
  - invalid numbers (NaN, infinity, text, booleans, absurd sizes), impossible dates, currencies that are not 3-letter codes;
  - over-long text, malformed line items, unknown fields.
- **Headers:** the API sends `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and `Cache-Control: no-store`; the frontend sends a `frame-ancestors 'none'` CSP plus the same protections.
- **Known limits:**
  - The token is kept in browser storage (an XSS bug would expose it; React escapes all output and no raw HTML is rendered).
  - Logout does not revoke a token before it expires.
  - Rate limits are per process (move to Redis when running several workers).

## Design Decisions

- **Why FastAPI + Python:** OCR (`pytesseract` + `Pillow`), PDF parsing (`pypdf`), and Excel parsing (`openpyxl`, `xlrd`) live natively in the Python ecosystem, while FastAPI provides strict Pydantic validation matching the frontend contract.
- **Why `pypdf` + `Pillow` instead of `PyMuPDF`:** On Windows hosts with strict Application Control policies, unsigned native `.pyd` extensions such as PyMuPDF's `_mupdf.pyd` can be blocked at DLL load time. Pure-Python `pypdf` paired with `Pillow` + `Tesseract` runs reliably without triggering DLL policy blocks.
- **When to switch Database (SQLite → PostgreSQL):** SQLite (`WAL` mode) fits single-node local assessment and prototyping cleanly. Move to PostgreSQL (with `pgvector` for embeddings) when multiple API workers/containers need concurrent writes or >100k documents.
- **When to switch Queue (`BackgroundTasks` → Celery/RQ + Redis):** FastAPI `BackgroundTasks` executes in-process without extra infrastructure. Move to Redis + Celery/RQ when OCR throughput requires horizontal worker scaling, retries across process restarts, or strict job concurrency limits.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/SCHEMA.md](docs/SCHEMA.md)
- [docs/AI_PROMPTS.md](docs/AI_PROMPTS.md)
- [docs/EVALUATION.md](docs/EVALUATION.md)
- [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md)
- [data/demo/README.md](data/demo/README.md) — demo files and how to try each feature
- [docs/WALKTHROUGH_SCRIPT.md](docs/WALKTHROUGH_SCRIPT.md)
