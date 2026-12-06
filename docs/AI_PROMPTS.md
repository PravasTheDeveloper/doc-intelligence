# AI Prompts & AI-Assistance Disclosure

## Production AI Prompts Used by the Backend

### 1. Invoice & Receipt Extraction System Prompt

Defined in `backend/app/extractor.py` (`EXTRACTION_SYSTEM_PROMPT`) and sent to `POST {OPENAI_BASE_URL}/chat/completions` whenever `OPENAI_API_KEY` is configured. The default model is `gpt-5.4-nano` (`OPENAI_MODEL`), called with Structured Outputs (`response_format` = strict `json_schema`, see `INVOICE_JSON_SCHEMA`) and `reasoning_effort` from `OPENAI_REASONING_EFFORT` (default `none`). GPT-5 models reject custom `temperature`, so it is only sent (as `0`) to non-reasoning models such as `gpt-4o-mini`. The model output is sanitized (`sanitize_llm_output`) before it is stored; any API error or malformed reply falls back to local rules and is logged.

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

This project was built with AI coding assistants working from the assessment brief, with a human directing, reviewing and testing the work:

- **Antigravity / Gemini:** initial scaffolding of the Next.js UI and the first version of the FastAPI backend modules, the synthetic sample generator (`scripts/generate_samples.py`), the first test suite and documentation drafts.
- **Claude Code (Anthropic):** review of the whole system against the brief, then:
  - connecting the frontend to the real API (it previously used sample data);
  - per-user data isolation, PDF↔PDF / PDF↔Excel cross-verification;
  - the GPT-5.4 nano integration (strict JSON schema, `reasoning_effort`, sanitizing, fallback);
  - splitting large multi-invoice PDFs, pipeline failure handling, upload limits;
  - a security and field-validation review with fixes (token secret, login limits, strict correction checks, extra validation rules, security headers);
  - new tests (isolation, cross-verification, LLM handling, large PDFs, failures, TIFF, security, field validation), the rewritten evaluation script and updated documentation.
- **What was verified, and how:**
  - `pytest` (76 tests, see [TEST_RESULTS.md](TEST_RESULTS.md)) against real generated PDFs, images, spreadsheets, SQLite and Tesseract OCR; model calls are mocked in tests.
  - `scripts/evaluate.py` on the 20 labeled samples in both local mode and with the real `gpt-5.4-nano` API, plus a 1,000-page stress PDF ([EVALUATION.md](EVALUATION.md)).
  - Frontend `tsc` + `eslint`, and manual checks in a browser of login, upload, document detail, cross-verification and split-invoice views.
- **Not covered by automated tests:** the frontend has no automated UI tests; real-world (non-generated) invoices were only tried by hand.
