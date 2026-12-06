# Database Schema — Doc Intelligence

The backend uses SQLite (`PRAGMA foreign_keys = ON;`, `WAL` journal mode) with the six core tables specified for Doc Intelligence.

## Entity Relationship Diagram

```mermaid
erDiagram
    users ||--o{ documents : uploads
    documents ||--o{ documents : "split into"
    users ||--o{ corrections : records
    documents ||--o| extracted_data : has
    documents ||--o{ validation_errors : flags
    documents ||--o{ processing_history : logs
    documents ||--o{ corrections : tracks

    users {
        TEXT id PK
        TEXT name
        TEXT email UK
        TEXT password_hash
        TEXT created_at
    }

    documents {
        TEXT id PK
        TEXT user_id FK
        TEXT filename
        TEXT file_type
        TEXT file_path
        TEXT status
        INTEGER progress
        TEXT supplier_name
        REAL total
        TEXT currency
        INTEGER needs_review
        TEXT raw_text
        TEXT extraction_mode
        TEXT parent_id FK
        TEXT page_range
        TEXT created_at
        TEXT updated_at
    }

    extracted_data {
        TEXT id PK
        TEXT document_id UK
        TEXT invoice_number
        TEXT invoice_date
        TEXT supplier_name
        TEXT customer_name
        REAL subtotal
        REAL tax
        REAL total
        TEXT currency
        TEXT line_items_json
        TEXT confidence_json
        TEXT extraction_mode
        TEXT embedding_json
        TEXT updated_at
    }

    validation_errors {
        TEXT id PK
        TEXT document_id FK
        TEXT field
        TEXT message
        TEXT severity
        TEXT created_at
    }

    processing_history {
        TEXT id PK
        TEXT document_id FK
        TEXT timestamp
        TEXT status
        TEXT message
    }

    corrections {
        TEXT id PK
        TEXT document_id FK
        TEXT user_id FK
        TEXT field
        TEXT old_value
        TEXT new_value
        TEXT corrected_at
    }
```

## Tables

### 1. `users`
Stores user accounts for authentication. Passwords are stored as salted `PBKDF2-HMAC-SHA256` hashes (`<salt_hex>$<hash_hex>`), never in plain text.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | `PRIMARY KEY` | Unique user ID (e.g. `user-demo-1`). |
| `name` | `TEXT` | `NOT NULL` | Display name of the user. |
| `email` | `TEXT` | `NOT NULL UNIQUE` | Normalized lowercase email address. |
| `password_hash` | `TEXT` | `NOT NULL` | Salted PBKDF2-HMAC-SHA256 hash. |
| `created_at` | `TEXT` | `NOT NULL` | ISO-8601 UTC timestamp. |

### 2. `documents`
Tracks every uploaded file, its processing lifecycle (`QUEUED`, `PROCESSING`, `DONE`, `FAILED`), summary invoice columns used in list/search endpoints, and raw extracted text.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | `PRIMARY KEY` | Unique document ID (`doc-<hex>`). |
| `user_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY -> users(id) ON DELETE CASCADE` | Uploading user. |
| `filename` | `TEXT` | `NOT NULL` | Original uploaded filename. |
| `file_type` | `TEXT` | `NOT NULL` | Normalized type (`PDF`, `JPG`, `PNG`, `TIFF`, `XLSX`, `XLS`, `CSV`). |
| `file_path` | `TEXT` | `NOT NULL` | Local disk path in storage. |
| `status` | `TEXT` | `NOT NULL`, `CHECK IN ('QUEUED','PROCESSING','DONE','FAILED')` | Current pipeline state. |
| `progress` | `INTEGER` | `NOT NULL DEFAULT 0` | Percentage (`0`–`100`) for `/status` polling. |
| `supplier_name` | `TEXT` | `NULL` | Denormalized supplier name for list/search speed. |
| `total` | `REAL` | `NULL` | Denormalized total amount. |
| `currency` | `TEXT` | `NULL` | Denormalized currency code (`USD`, `EUR`, etc.). |
| `needs_review` | `INTEGER` | `NOT NULL DEFAULT 0` | Boolean (`0` or `1`) set when validation finds errors/warnings or processing fails. |
| `raw_text` | `TEXT` | `NOT NULL DEFAULT ''` | Normalized extracted text across pages/sheets/rows. |
| `extraction_mode` | `TEXT` | `NULL` | `llm`, `local_fallback`, or `split` (a file that was split into invoices). |
| `parent_id` | `TEXT` | `NULL` | For an invoice cut out of a multi-invoice PDF: the original upload's `documents.id`. Indexed (`idx_documents_parent`). |
| `page_range` | `TEXT` | `NULL` | Pages of the original PDF this invoice covers (`"3"` or `"4-6"`). |
| `created_at` | `TEXT` | `NOT NULL` | ISO-8601 UTC upload timestamp. |
| `updated_at` | `TEXT` | `NOT NULL` | ISO-8601 UTC last update timestamp. |

### 3. `extracted_data`
Holds the structured invoice extraction output (`1:1` with `documents`), serialized line items, per-field confidence scores (`0`–`1`), and optional semantic embedding vector.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | `PRIMARY KEY` | Unique extraction row ID. |
| `document_id` | `TEXT` | `NOT NULL UNIQUE`, `FOREIGN KEY -> documents(id) ON DELETE CASCADE` | Owning document. |
| `invoice_number` | `TEXT` | `NULL` | Extracted invoice identifier. |
| `invoice_date` | `TEXT` | `NULL` | Extracted invoice date (`YYYY-MM-DD`). |
| `supplier_name` | `TEXT` | `NULL` | Extracted vendor/supplier name. |
| `customer_name` | `TEXT` | `NULL` | Extracted buyer/bill-to name. |
| `subtotal` | `REAL` | `NULL` | Extracted subtotal before tax. |
| `tax` | `REAL` | `NULL` | Extracted tax amount. |
| `total` | `REAL` | `NULL` | Extracted grand total. |
| `currency` | `TEXT` | `NULL` | Extracted currency code (`USD`, `EUR`, `GBP`, `BDT`, etc.). |
| `line_items_json` | `TEXT` | `NOT NULL DEFAULT '[]'` | JSON array of `{ description, quantity, unit_price, amount }`. |
| `confidence_json` | `TEXT` | `NOT NULL DEFAULT '{}'` | JSON map of field name to `0.0`–`1.0` confidence score. |
| `extraction_mode` | `TEXT` | `NOT NULL DEFAULT 'local_fallback'` | `llm` or `local_fallback`. |
| `embedding_json` | `TEXT` | `NULL` | Optional JSON float vector when OpenAI embeddings are enabled. |
| `updated_at` | `TEXT` | `NOT NULL` | ISO-8601 UTC timestamp. |

### 4. `validation_errors`
Stores validation issues (`error` or `warning`) produced after extraction or reprocessing.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | `PRIMARY KEY` | Unique validation record ID. |
| `document_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY -> documents(id) ON DELETE CASCADE` | Owning document. |
| `field` | `TEXT` | `NOT NULL` | Affected field name (e.g., `subtotal`, `invoice_date`, `file`). |
| `message` | `TEXT` | `NOT NULL` | Human-readable explanation of the validation issue. |
| `severity` | `TEXT` | `NOT NULL`, `CHECK IN ('error','warning')` | Issue severity level. |
| `created_at` | `TEXT` | `NOT NULL` | ISO-8601 UTC timestamp. |

### 5. `processing_history`
Append-only timeline of processing events for a document (`QUEUED`, `PROCESSING`, `DONE`, `FAILED`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | `PRIMARY KEY` | Unique history entry ID. |
| `document_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY -> documents(id) ON DELETE CASCADE` | Owning document. |
| `timestamp` | `TEXT` | `NOT NULL` | ISO-8601 UTC timestamp. |
| `status` | `TEXT` | `NOT NULL`, `CHECK IN ('QUEUED','PROCESSING','DONE','FAILED')` | Status reached at this event. |
| `message` | `TEXT` | `NOT NULL` | Step summary or failure reason. |

### 6. `corrections`
Audit log of manual field edits submitted via `PATCH /api/documents/{id}`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | `PRIMARY KEY` | Unique correction ID. |
| `document_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY -> documents(id) ON DELETE CASCADE` | Edited document. |
| `user_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY -> users(id) ON DELETE CASCADE` | User who saved the correction. |
| `field` | `TEXT` | `NOT NULL` | Name of the corrected field (e.g. `total`, `line_items`). |
| `old_value` | `TEXT` | `NULL` | JSON-serialized previous value. |
| `new_value` | `TEXT` | `NULL` | JSON-serialized updated value. |
| `corrected_at` | `TEXT` | `NOT NULL` | ISO-8601 UTC timestamp. |
