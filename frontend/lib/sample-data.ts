import type { LandingSamplePreview, LandingSampleStat } from "./types";

/**
 * Static content for the public landing page only. All app data (auth, documents,
 * extraction, validation, search) comes from the backend API in `lib/api.ts`.
 */

/** Seeded by the backend at startup (`backend/app/auth.py`). */
export const DEMO_ACCOUNT_CREDENTIALS = {
  email: "demo@docintelligence.com",
  password: "demo12345",
};

/** Measured on the 20-document labeled dataset (see docs/EVALUATION.md). */
export const LANDING_SAMPLE_STATS: LandingSampleStat[] = [
  { label: "Documents processed successfully (eval set)", value: "95%" },
  { label: "Avg. processing time per document", value: "0.4s" },
  { label: "Field accuracy on eval set (local rules)", value: "99.4%" },
  { label: "Supported formats", value: "7 types" },
];

export const LANDING_SAMPLE_PREVIEW: LandingSamplePreview = {
  filename: "northstar-medical-inv-2048.pdf",
  file_type: "PDF",
  status: "DONE",
  invoice_number: "INV-2048",
  invoice_date: "2026-11-27",
  supplier_name: "Northstar Medical Supplies Ltd.",
  subtotal: "$1,350.00",
  tax: "$135.00",
  total: "$1,485.00",
  line_items_count: 3,
};
