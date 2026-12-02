# AI Prompts & AI-Assistance Disclosure

## Production AI Prompts Used by the Backend

### 1. Invoice & Receipt Extraction System Prompt

Defined in `backend/app/extractor.py` (`EXTRACTION_SYSTEM_PROMPT`) and sent to `POST {OPENAI_BASE_URL}/chat/completions` (`temperature=0`, `response_format={"type": "json_object"}`) whenever `OPENAI_API_KEY` is configured:

```text
You are an AI invoice and receipt data extraction engine.
Extract structured fields from the provided document text and return valid JSON only.
Never guess or invent missing values; set missing fields to null.
Return this exact JSON structure:
{
  "invoice_number": string | null,
  "invoice_date": "YYYY-MM-DD" | null,
  "supplier_name": string | null,
  "customer_name": string | null,
  "subtotal": number | null,
  "tax": number | null,
  "total": number | null,
  "currency": string | null,
  "line_items": [
    {
      "description": string,
      "quantity": number,
      "unit_price": number,
      "amount": number
    }
  ],
  "confidence": {
    "invoice_number": number,
    "invoice_date": number,
    "supplier_name": number,
    "customer_name": number,
    "subtotal": number,
    "tax": number,
    "total": number,
    "currency": number,
    "line_items": number
  }
}
Confidence scores must be floats between 0.0 and 1.0.
```

- **User message:** Normalized `raw_text` produced by the parser/OCR stage (truncated to 12,000 characters).
- **Fallback behavior:** When `OPENAI_API_KEY` is empty or the API call fails, `extract_with_local_rules` runs locally (`extraction_mode: "local_fallback"`) without guessing missing values.

### 2. Semantic Search Embedding Input

Defined in `backend/app/pipeline.py` and `backend/app/search.py`:

- When `OPENAI_API_KEY` is set, the backend requests vector embeddings from `POST {OPENAI_BASE_URL}/embeddings` (`model=OPENAI_EMBEDDING_MODEL`) for:
  - **Document indexing text:** `"{filename} {supplier_name} {invoice_number} {raw_text}"` (truncated to 8,000 characters).
  - **Query text:** Raw `q` parameter from `GET /api/documents/search?q=...&semantic=true`.
- When `OPENAI_API_KEY` is absent, semantic search runs `local_similarity_fallback` using word + character 3-gram cosine similarity.

---

## AI-Assistance Disclosure

This assessment project was built with AI coding assistance (Antigravity / Gemini) working iteratively from the Frontend and Backend specifications:

- **AI-assisted parts:**
  - Scaffolding the Next.js frontend UI components, responsive layouts, and sample data layer.
  - Implementing the FastAPI backend modules (`auth.py`, `parser.py`, `extractor.py`, `validator.py`, `search.py`, `pipeline.py`, `documents.py`, `db.py`), synthetic labeled dataset generator (`scripts/generate_samples.py`), automated `pytest` test suite, and documentation drafts.
- **Human / environment verification:**
  - All unit, integration, and end-to-end API/browser tests and dataset evaluation runs (`scripts/evaluate.py`, `pytest`, `npm run build`) were executed locally against real generated files, SQLite storage, and Tesseract OCR `v5.5.3`—with measured results recorded directly in `docs/EVALUATION.md`.
