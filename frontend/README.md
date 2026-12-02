# Doc Intelligence — Frontend

Frontend interface for **Doc Intelligence**, an AI-powered document intelligence application for invoices and receipts from PDFs, scanned images, Excel workbooks, and CSV files.

## Run Locally

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

To run lint, typechecking, and a production build:

```bash
npm run lint
npx tsc --noEmit
npm run build
```

## Routes

- `/` — Public landing page (hero with sample extracted invoice preview, sample stats strip, 6-card features grid, 3-step how-it-works, CTA, and footer)
- `/signup` — Public demo sign-up page
- `/login` — Public demo log-in page (includes one-click `"Try the demo account"` for `demo@docintelligence.com` / `demo12345`)
- `/dashboard` — Protected dashboard with 4 summary stat cards and 5 most recent documents
- `/upload` — Protected multi-file drag-and-drop and file picker upload page
- `/documents` — Protected searchable and filterable documents table
- `/documents/[id]` — Protected document detail with editable extracted fields, validation errors, raw text viewer, processing history, 2s status polling, and Reprocess action

## Sample Data & Backend Integration

- All sample documents, landing sample metrics/preview data, and demo authentication live in a single file: [lib/sample-data.ts](lib/sample-data.ts).
- While `IS_SAMPLE_DATA` is `true`, authenticated app pages display the `"Demo data — backend not connected yet"` banner.
- To connect the real backend later, replace the exported functions in [lib/sample-data.ts](lib/sample-data.ts) with API calls matching the shapes in [lib/types.ts](lib/types.ts).

## Spec Notes & Simple Choices

- **File extension normalization:** Both `.jpg`/`.jpeg` (stored as `JPG`) and `.tif`/`.tiff` (stored as `TIFF`) are accepted alongside `.pdf`, `.png`, `.xlsx`, `.xls`, and `.csv`. Any other file type is rejected immediately before upload.
- **Session persistence in demo mode:** Registered demo accounts are saved in `localStorage`. Login sessions respect `"Remember me"` (`localStorage` when checked, `sessionStorage` when unchecked). Uploaded files, edited fields, and reprocessed statuses persist in `sessionStorage` for the active browser session.
- **Hero `"Upload a document"` button:** Routes unauthenticated visitors to `/login` (which links to `/signup` and includes the one-click demo account option).
- **Date input type:** `invoice_date` uses a plain text input so extracted dates in any format remain editable without browser date-picker formatting issues.
- **Empty vs. filtered-empty state:** When no documents exist, pages display `"No documents yet"`. On `/documents`, when documents exist but active search/filter criteria match none, a filter-specific empty message with a `"Clear filters"` action is shown.
