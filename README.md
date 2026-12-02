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
3. **Parsing & OCR:** Uses `pypdf` for digital PDFs, `Pillow` (grayscale, 2x upscale for small scans, autocontrast, median denoise, Otsu binarization) + `Tesseract OCR` for images and scanned PDFs, `openpyxl`/`xlrd` across all Excel sheets, and `csv` for CSVs.
4. **Extraction & Validation:** Extracts structured invoice JSON + `0–1` per-field confidence scores (`llm` when `OPENAI_API_KEY` is configured, `local_fallback` otherwise) and runs 6 validation checks (required fields, arithmetic totals, duplicate invoice detection, date sanity, currency presence/consistency, cross-verification against other copies of the same invoice).
5. **Cross-Verification (PDF ↔ PDF, PDF ↔ Excel/CSV/image):** Documents that carry the same invoice number are compared field by field (amounts within `0.01`, supplier names ignoring suffixes like `Ltd`) and line by line (line items paired by fuzzy description match to tolerate OCR noise). Disagreements are added as a `cross_verification` validation error and set `needs_review`. `GET /api/documents/{id}/cross-verify` returns the comparison; `?against={other_id}` compares any two of the user's documents.
6. **Per-User Data Isolation:** Every document endpoint only returns and modifies the signed-in user's documents; other users' documents respond `404`. Duplicate and cross-verification checks are also scoped to the user.
7. **Search & Corrections:** Keyword search across metadata + `raw_text`, semantic search (`openai_embeddings` when configured, `local_similarity_fallback` via token + 3-gram cosine similarity otherwise), manual `PATCH` corrections logged in `corrections`, and `FAILED` job reprocessing.

## Setup & One-Command Start

### Backend (FastAPI)

From `backend/` (with `venv` already created, or create via `py -m venv venv`):

```powershell
cd backend
.\venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

API runs at `http://127.0.0.1:8000` (interactive OpenAPI docs at `http://127.0.0.1:8000/docs`).

> **Environment prerequisites:** Requires `Tesseract OCR` installed (configured via `DOC_INTEL_TESSERACT_CMD`, defaulting to `C:\Program Files\Tesseract-OCR\tesseract.exe` on Windows). Never commit `.env` or API keys.

### Frontend (Next.js)

```bash
cd frontend
npm install
npm run dev
```

Frontend runs at `http://localhost:3000` and talks to the backend at `http://127.0.0.1:8000` by default. To point it elsewhere, set `NEXT_PUBLIC_API_URL` (for example in `frontend/.env.local`). The backend allows CORS from `http://localhost:3000` and `http://127.0.0.1:3000`.

Log in with the seeded demo account (`demo@docintelligence.com` / `demo12345`) or sign up. Each account only sees its own documents.

## Active AI & Search Modes (Honest Disclosure)

- **Default (no API key in `backend/.env`):**
  - Extraction mode: **`local_fallback`** (regex + table/layout heuristics with `0.0–1.0` confidence scores).
  - Semantic search mode: **`local_similarity_fallback`** (token + character 3-gram cosine similarity).
- **When `OPENAI_API_KEY` is configured in `backend/.env`:**
  - Extraction mode switches to **`llm`** (OpenAI-compatible `/chat/completions` JSON mode, falling back to local rules on network errors).
  - Semantic search switches to **`openai_embeddings`** (`/embeddings` vectors stored on `extracted_data`).

## Running Automated Tests

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -v
```

## Running the Labeled Dataset Evaluation

```powershell
cd backend
.\venv\Scripts\python.exe scripts/generate_samples.py
.\venv\Scripts\python.exe scripts/evaluate.py
```

This evaluates all 20 samples in `data/samples/` against `data/ground_truth.json` and writes real measured numbers to [docs/EVALUATION.md](docs/EVALUATION.md).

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
- [docs/WALKTHROUGH_SCRIPT.md](docs/WALKTHROUGH_SCRIPT.md)
