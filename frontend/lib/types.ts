export type DocumentStatus = "QUEUED" | "PROCESSING" | "DONE" | "FAILED";

export type ValidationSeverity = "error" | "warning";

export type AcceptedFileType =
  | "PDF"
  | "JPG"
  | "PNG"
  | "TIFF"
  | "XLSX"
  | "XLS"
  | "CSV";

export interface DocumentSummary {
  id: string;
  filename: string;
  file_type: string;
  status: DocumentStatus;
  supplier_name: string | null;
  total: number | null;
  currency: string | null;
  needs_review: boolean;
  created_at: string;
  invoice_number?: string | null;
  /** Set on an invoice split out of a multi-invoice PDF: the source document. */
  parent_id?: string | null;
  /** 1-based pages of the source PDF this invoice covers, e.g. "3-5". */
  page_range?: string | null;
}

export interface LineItem {
  description: string;
  quantity: number;
  unit_price: number;
  amount: number;
}

export type EditableField =
  | "invoice_number"
  | "invoice_date"
  | "supplier_name"
  | "customer_name"
  | "subtotal"
  | "tax"
  | "total"
  | "currency";

/** Values are null when the extractor could not find them (it never invents values). */
export interface ExtractedFields {
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: number | null;
  tax: number | null;
  total: number | null;
  currency: string | null;
  line_items: LineItem[];
  /** 0.0–1.0 per field, keyed by field name (plus "line_items"). */
  confidence: Record<string, number>;
  extraction_mode: string;
}

/** PATCH body: only the fields that changed. */
export type ExtractedFieldsUpdate = Partial<
  Pick<ExtractedFields, EditableField | "line_items">
>;

export interface ValidationError {
  field: string;
  message: string;
  severity: ValidationSeverity;
}

export interface ProcessingHistoryEntry {
  timestamp: string;
  status: DocumentStatus;
  message: string;
}

export interface CorrectionRecord {
  id: string;
  field: string;
  old_value: unknown;
  new_value: unknown;
  corrected_at: string;
  user_id: string;
}

export interface DocumentDetail extends DocumentSummary {
  extracted_fields: ExtractedFields | null;
  validation_errors: ValidationError[];
  raw_text: string;
  processing_history: ProcessingHistoryEntry[];
  corrections: CorrectionRecord[];
  /** Invoices found in this file when it held several. */
  children: DocumentSummary[];
}

export type CrossCheckStatus = "match" | "mismatch" | "missing";

export interface CrossFieldCheck {
  field: string;
  left: string | number | null;
  right: string | number | null;
  status: CrossCheckStatus;
  severity: ValidationSeverity | null;
}

export interface CrossLineItemCheck {
  description: string;
  left: LineItem | null;
  right: LineItem | null;
  status: CrossCheckStatus;
  differences: string[];
}

export interface CrossVerificationResult {
  document_id: string;
  against_id: string;
  against_filename: string;
  against_file_type: string;
  verdict: "MATCH" | "MISMATCH";
  mismatch_count: number;
  fields: CrossFieldCheck[];
  line_items: CrossLineItemCheck[];
}

export interface AuthUser {
  id: string;
  name: string;
  email: string;
}

export interface LandingSampleStat {
  label: string;
  value: string;
}

export interface LandingSamplePreview {
  filename: string;
  file_type: string;
  status: DocumentStatus;
  invoice_number: string;
  invoice_date: string;
  supplier_name: string;
  subtotal: string;
  tax: string;
  total: string;
  line_items_count: number;
}
