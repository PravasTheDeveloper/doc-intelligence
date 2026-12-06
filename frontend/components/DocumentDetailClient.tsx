"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  CheckCircleIcon,
} from "@/components/Icons";
import { EmptyState, ErrorState, LoadingState } from "@/components/PageStates";
import { NeedsReviewFlag, StatusBadge } from "@/components/StatusBadge";
import { CrossVerificationPanel } from "@/components/CrossVerificationPanel";
import {
  getDocumentById,
  reprocessDocument,
  updateDocumentFields,
} from "@/lib/api";
import type {
  DocumentDetail,
  EditableField,
  ExtractedFields,
  ExtractedFieldsUpdate,
  LineItem,
} from "@/lib/types";

interface LineItemForm {
  description: string;
  quantity: string;
  unit_price: string;
  amount: string;
}

interface ExtractedFieldsForm {
  invoice_number: string;
  invoice_date: string;
  supplier_name: string;
  customer_name: string;
  subtotal: string;
  tax: string;
  total: string;
  currency: string;
  line_items: LineItemForm[];
}

const TEXT_FIELDS = [
  "invoice_number",
  "invoice_date",
  "supplier_name",
  "customer_name",
  "currency",
] as const satisfies readonly EditableField[];
const NUMBER_FIELDS = ["subtotal", "tax", "total"] as const satisfies readonly EditableField[];

const FIELD_LABELS: Record<string, string> = {
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  supplier_name: "Supplier name",
  customer_name: "Customer name",
  subtotal: "Subtotal",
  tax: "Tax",
  total: "Total",
  currency: "Currency",
  line_items: "Line items",
};

function numToInput(value: number | null): string {
  return value === null || value === undefined ? "" : String(value);
}

function toFormState(fields: ExtractedFields): ExtractedFieldsForm {
  return {
    invoice_number: fields.invoice_number ?? "",
    invoice_date: fields.invoice_date ?? "",
    supplier_name: fields.supplier_name ?? "",
    customer_name: fields.customer_name ?? "",
    subtotal: numToInput(fields.subtotal),
    tax: numToInput(fields.tax),
    total: numToInput(fields.total),
    currency: fields.currency ?? "",
    line_items: fields.line_items.map((item) => ({
      description: item.description,
      quantity: String(item.quantity),
      unit_price: String(item.unit_price),
      amount: String(item.amount),
    })),
  };
}

function areFormsEqual(
  a: ExtractedFieldsForm | null,
  b: ExtractedFieldsForm | null
): boolean {
  if (!a || !b) return a === b;
  if (
    a.invoice_number !== b.invoice_number ||
    a.invoice_date !== b.invoice_date ||
    a.supplier_name !== b.supplier_name ||
    a.customer_name !== b.customer_name ||
    a.subtotal !== b.subtotal ||
    a.tax !== b.tax ||
    a.total !== b.total ||
    a.currency !== b.currency ||
    a.line_items.length !== b.line_items.length
  ) {
    return false;
  }

  return a.line_items.every((item, idx) => {
    const other = b.line_items[idx];
    return (
      item.description === other.description &&
      item.quantity === other.quantity &&
      item.unit_price === other.unit_price &&
      item.amount === other.amount
    );
  });
}

/** Empty input means "unknown" (null); the backend flags missing required values. */
function parseOptionalNumber(value: string, label: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  return parseNumberField(trimmed, label);
}

/** Same limits as the backend (app/fieldrules.py), so mistakes show before saving. */
const MAX_ABS_AMOUNT = 1e12;
const TEXT_MAX_LENGTH: Record<string, number> = {
  invoice_number: 64,
  supplier_name: 200,
  customer_name: 200,
};

function parseNumberField(value: string, label: string): number {
  const trimmed = value.trim();
  if (trimmed === "") {
    throw new Error(`${label} is required.`);
  }
  const num = Number(trimmed);
  if (!Number.isFinite(num)) {
    throw new Error(`${label} must be a valid number.`);
  }
  if (Math.abs(num) > MAX_ABS_AMOUNT) {
    throw new Error(`${label} is too large.`);
  }
  return num;
}

function requireText(value: string, label: string, maxLength: number): string {
  const cleaned = value.replace(/\s+/g, " ").trim();
  if (!cleaned) throw new Error(`${label} is required.`);
  if (cleaned.length > maxLength) {
    throw new Error(`${label} must be at most ${maxLength} characters.`);
  }
  return cleaned;
}

function isRealIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [y, m, d] = value.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return (
    date.getUTCFullYear() === y &&
    date.getUTCMonth() === m - 1 &&
    date.getUTCDate() === d
  );
}

/** Empty means "unknown" (null). Throws with a readable message for invalid values. */
function cleanTextField(field: string, value: string): string | null {
  const cleaned = value.replace(/\s+/g, " ").trim();
  if (!cleaned) return null;
  if (field === "invoice_date") {
    if (!isRealIsoDate(cleaned)) {
      throw new Error("Invoice date must be a real date in the format YYYY-MM-DD.");
    }
    return cleaned;
  }
  if (field === "currency") {
    const code = cleaned.toUpperCase();
    if (!/^[A-Z]{3}$/.test(code)) {
      throw new Error("Currency must be a 3-letter code such as USD, EUR or GBP.");
    }
    return code;
  }
  const max = TEXT_MAX_LENGTH[field] ?? 200;
  if (cleaned.length > max) {
    throw new Error(`${FIELD_LABELS[field] ?? field} must be at most ${max} characters.`);
  }
  return cleaned;
}

function formatAuditValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "(empty)";
  if (Array.isArray(value)) return `${value.length} line item(s)`;
  return String(value);
}

function ConfidenceChip({ value }: { value: number | undefined }) {
  if (value === undefined) return null;
  const pct = Math.round(value * 100);
  const tone =
    value >= 0.85
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : value >= 0.6
        ? "bg-amber-50 text-amber-800 border-amber-200"
        : "bg-red-50 text-red-700 border-red-200";
  return (
    <span
      title="Extraction confidence"
      className={`ml-2 rounded-md border px-1.5 py-px text-[10px] font-semibold tabular-nums ${tone}`}
    >
      {value === 0 ? "not found" : `${pct}%`}
    </span>
  );
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function DocumentDetailClient() {
  const params = useParams<{ id: string }>();
  const documentId = params?.id ?? "";

  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [formState, setFormState] = useState<ExtractedFieldsForm | null>(null);
  const [baselineForm, setBaselineForm] = useState<ExtractedFieldsForm | null>(
    null
  );

  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [isSaving, setIsSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const [isReprocessing, setIsReprocessing] = useState(false);
  const [reprocessError, setReprocessError] = useState<string | null>(null);

  const applyFetchedDocument = useCallback((fetched: DocumentDetail | null) => {
    setDoc(fetched);
    if (fetched?.extracted_fields) {
      const nextBaseline = toFormState(fetched.extracted_fields);
      setBaselineForm(nextBaseline);
      setFormState((prev) => prev ?? nextBaseline);
    } else {
      setBaselineForm(null);
      setFormState(null);
    }
  }, []);

  const handleRetry = useCallback(async () => {
    if (!documentId) return;
    setIsLoading(true);
    setLoadError(null);
    try {
      const fetched = await getDocumentById(documentId);
      applyFetchedDocument(fetched);
    } catch (err) {
      setLoadError(
        err instanceof Error ? err.message : "Could not load document."
      );
    } finally {
      setIsLoading(false);
    }
  }, [documentId, applyFetchedDocument]);

  useEffect(() => {
    if (!documentId) return;
    let active = true;

    getDocumentById(documentId)
      .then((fetched) => {
        if (!active) return;
        applyFetchedDocument(fetched);
        setLoadError(null);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(
          err instanceof Error ? err.message : "Could not load document."
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [documentId, applyFetchedDocument]);

  // Poll every 2 seconds while status is QUEUED or PROCESSING, and stop on DONE or FAILED.
  useEffect(() => {
    if (!doc) return;
    if (doc.status !== "QUEUED" && doc.status !== "PROCESSING") return;

    const timer = setInterval(() => {
      void getDocumentById(doc.id)
        .then((updated) => {
          if (updated) {
            applyFetchedDocument(updated);
          }
        })
        .catch(() => {
          // Keep polling on transient read errors.
        });
    }, 2000);

    return () => clearInterval(timer);
  }, [doc, applyFetchedDocument]);

  const isDirty = useMemo(
    () => !areFormsEqual(formState, baselineForm),
    [formState, baselineForm]
  );

  const handleFieldChange = (
    field: Exclude<keyof ExtractedFieldsForm, "line_items">,
    value: string
  ) => {
    setSaveMessage(null);
    setFormState((prev) => (prev ? { ...prev, [field]: value } : prev));
  };

  const handleLineItemChange = (
    index: number,
    field: keyof LineItemForm,
    value: string
  ) => {
    setSaveMessage(null);
    setFormState((prev) => {
      if (!prev) return prev;
      const nextLines = prev.line_items.map((item, i) =>
        i === index ? { ...item, [field]: value } : item
      );
      return { ...prev, line_items: nextLines };
    });
  };

  const handleSave = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!doc || !formState || !isDirty) return;

    setIsSaving(true);
    setSaveMessage(null);

    try {
      if (!baselineForm) return;
      const parsedLineItems: LineItem[] = formState.line_items.map(
        (item, index) => ({
          description: requireText(
            item.description,
            `Line item ${index + 1} description`,
            500
          ),
          quantity: parseNumberField(
            item.quantity,
            `Line item ${index + 1} quantity`
          ),
          unit_price: parseNumberField(
            item.unit_price,
            `Line item ${index + 1} unit price`
          ),
          amount: parseNumberField(
            item.amount,
            `Line item ${index + 1} amount`
          ),
        })
      );

      // Send only the fields that changed, so the audit log records real corrections only.
      const payload: ExtractedFieldsUpdate = {};
      for (const field of TEXT_FIELDS) {
        if (formState[field] !== baselineForm[field]) {
          payload[field] = cleanTextField(field, formState[field]);
        }
      }
      for (const field of NUMBER_FIELDS) {
        if (formState[field] !== baselineForm[field]) {
          payload[field] = parseOptionalNumber(formState[field], FIELD_LABELS[field]);
        }
      }
      const lineItemsChanged =
        JSON.stringify(formState.line_items) !==
        JSON.stringify(baselineForm.line_items);
      if (lineItemsChanged) {
        payload.line_items = parsedLineItems;
      }

      const saved = await updateDocumentFields(doc.id, payload);
      setDoc(saved);
      if (saved.extracted_fields) {
        const nextForm = toFormState(saved.extracted_fields);
        setBaselineForm(nextForm);
        setFormState(nextForm);
      }
      setSaveMessage({
        type: "success",
        text: "Changes saved successfully.",
      });
    } catch (err) {
      setSaveMessage({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to save changes.",
      });
    } finally {
      setIsSaving(false);
    }
  };

  const handleReprocess = async () => {
    if (!doc || doc.status !== "FAILED") return;
    setIsReprocessing(true);
    setReprocessError(null);
    setSaveMessage(null);
    try {
      await reprocessDocument(doc.id);
      const updated = await getDocumentById(doc.id);
      applyFetchedDocument(updated);
    } catch (err) {
      setReprocessError(
        err instanceof Error ? err.message : "Failed to reprocess document."
      );
    } finally {
      setIsReprocessing(false);
    }
  };

  if (isLoading) {
    return <LoadingState message="Loading document details..." />;
  }

  if (loadError) {
    return <ErrorState message={loadError} onRetry={() => void handleRetry()} />;
  }

  if (!doc) {
    return (
      <div className="space-y-4">
        <EmptyState
          message="No documents yet"
          description="The requested document could not be found."
        />
        <div className="text-center">
          <Link
            href="/documents"
            className="text-sm font-semibold text-indigo-600 hover:text-indigo-700"
          >
            Back to Documents
          </Link>
        </div>
      </div>
    );
  }

  const isPolling = doc.status === "QUEUED" || doc.status === "PROCESSING";
  const confidence = doc.extracted_fields?.confidence ?? {};

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <div className="space-y-2 min-w-0">
          <Link
            href="/documents"
            className="inline-block text-sm font-semibold text-indigo-600 hover:text-indigo-700"
          >
            Back to Documents
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-xl font-bold tracking-tight text-slate-900 break-all sm:text-2xl">
              {doc.filename}
            </h2>
            <span className="rounded-lg bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">
              {doc.file_type}
            </span>
            <StatusBadge status={doc.status} />
            {doc.needs_review ? (
              <NeedsReviewFlag needsReview={doc.needs_review} />
            ) : null}
          </div>
          {doc.parent_id ? (
            <p className="text-xs text-slate-600">
              Invoice on pages {doc.page_range} of{" "}
              <Link
                href={`/documents/${doc.parent_id}`}
                className="font-semibold text-indigo-600 hover:underline"
              >
                the original file
              </Link>
            </p>
          ) : null}
          <p className="text-xs text-slate-500">
            Uploaded {formatTimestamp(doc.created_at)}
            {isPolling ? " · Refreshing status every 2 seconds..." : ""}
          </p>
        </div>

        {doc.status === "FAILED" ? (
          <button
            type="button"
            disabled={isReprocessing}
            onClick={() => void handleReprocess()}
            className="rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:from-indigo-700 hover:to-violet-700 hover:shadow-md disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
          >
            {isReprocessing ? "Reprocessing..." : "Reprocess"}
          </button>
        ) : null}
      </div>

      {reprocessError ? (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-800"
        >
          <AlertCircleIcon className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
          <span>{reprocessError}</span>
        </div>
      ) : null}

      {isPolling ? (
        <div
          role="status"
          className="flex items-center gap-3 rounded-2xl border border-blue-200 bg-blue-50 px-5 py-4 text-sm text-blue-900"
        >
          <div
            aria-hidden="true"
            className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-blue-200 border-t-blue-700"
          />
          <span>
            Document is currently <strong>{doc.status}</strong>. Status
            refreshes automatically every 2 seconds.
          </span>
        </div>
      ) : null}

      {doc.children.length > 0 ? (
        <section
          aria-label="Invoices in this file"
          className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
        >
          <h3 className="text-base font-semibold text-slate-900">
            Invoices found in this file ({doc.children.length})
          </h3>
          <p className="mt-1 text-sm text-slate-600">
            This PDF holds several invoices. Each one was extracted and validated separately.
          </p>
          <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                <tr>
                  <th scope="col" className="px-4 py-2 font-semibold">Pages</th>
                  <th scope="col" className="px-4 py-2 font-semibold">Invoice</th>
                  <th scope="col" className="px-4 py-2 font-semibold">Supplier</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Total</th>
                  <th scope="col" className="px-4 py-2 font-semibold">Status</th>
                  <th scope="col" className="px-4 py-2 font-semibold">Review</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {doc.children.map((child) => (
                  <tr key={child.id} className="hover:bg-indigo-50/40">
                    <td className="px-4 py-2 tabular-nums text-slate-700 whitespace-nowrap">
                      {child.page_range}
                    </td>
                    <td className="px-4 py-2">
                      <Link
                        href={`/documents/${child.id}`}
                        className="font-semibold text-indigo-600 hover:underline"
                      >
                        {child.invoice_number ?? "Open"}
                      </Link>
                    </td>
                    <td className="px-4 py-2 text-slate-700">{child.supplier_name ?? "—"}</td>
                    <td className="px-4 py-2 text-right tabular-nums text-slate-900 whitespace-nowrap">
                      {child.total === null
                        ? "—"
                        : `${child.total.toLocaleString("en-US", {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}${child.currency ? ` ${child.currency}` : ""}`}
                    </td>
                    <td className="px-4 py-2 whitespace-nowrap">
                      <StatusBadge status={child.status} />
                    </td>
                    <td className="px-4 py-2 whitespace-nowrap">
                      <NeedsReviewFlag needsReview={child.needs_review} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <section
        aria-label="Validation errors"
        className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
      >
        <h3 className="text-base font-semibold text-slate-900">
          Validation errors
        </h3>
        {doc.validation_errors.length === 0 ? (
          <div className="mt-2.5 flex items-center gap-2 text-sm text-slate-600">
            <CheckCircleIcon className="h-4 w-4 text-emerald-600" />
            <span>No validation errors or warnings.</span>
          </div>
        ) : (
          <ul className="mt-3 space-y-2.5">
            {doc.validation_errors.map((issue, idx) => (
              <li
                key={`${issue.field}-${idx}`}
                className={`rounded-xl border px-4 py-3 text-sm ${
                  issue.severity === "error"
                    ? "border-red-200 bg-red-50 text-red-900"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                <div className="flex flex-wrap items-center gap-2">
                  {issue.severity === "error" ? (
                    <AlertCircleIcon className="h-4 w-4 text-red-600" />
                  ) : (
                    <AlertTriangleIcon className="h-4 w-4 text-amber-600" />
                  )}
                  <span
                    className={`rounded-md px-1.5 py-0.5 text-xs font-semibold uppercase ${
                      issue.severity === "error"
                        ? "bg-red-100 text-red-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {issue.severity}
                  </span>
                  <span className="font-mono text-xs font-semibold">
                    {issue.field}
                  </span>
                </div>
                <p className="mt-1.5">{issue.message}</p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section
        aria-label="Extracted invoice fields"
        className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-base font-semibold text-slate-900">
            Extracted invoice fields
          </h3>
          {doc.extracted_fields ? (
            <span
              title="llm = OpenAI-compatible model; local_fallback = rule-based extraction"
              className="rounded-lg bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700"
            >
              {doc.extracted_fields.extraction_mode}
            </span>
          ) : null}
        </div>

        {!formState ? (
          <p className="mt-2.5 text-sm text-slate-600">
            {doc.children.length > 0
              ? "This file was split into separate invoices; open one above to see its fields."
              : doc.status === "FAILED"
              ? "No extracted fields are available because processing failed."
              : "Extracted fields will appear here once processing finishes."}
          </p>
        ) : (
          <form onSubmit={(e) => void handleSave(e)} className="mt-4 space-y-6">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div>
                <label
                  htmlFor="field-invoice-number"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Invoice number
                  <ConfidenceChip value={confidence.invoice_number} />
                </label>
                <input
                  id="field-invoice-number"
                  maxLength={64}
                  type="text"
                  value={formState.invoice_number}
                  onChange={(e) =>
                    handleFieldChange("invoice_number", e.target.value)
                  }
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-invoice-date"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Invoice date
                  <ConfidenceChip value={confidence.invoice_date} />
                </label>
                <input
                  id="field-invoice-date"
                  maxLength={10}
                  placeholder="YYYY-MM-DD"
                  type="text"
                  value={formState.invoice_date}
                  onChange={(e) =>
                    handleFieldChange("invoice_date", e.target.value)
                  }
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-supplier-name"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Supplier name
                  <ConfidenceChip value={confidence.supplier_name} />
                </label>
                <input
                  id="field-supplier-name"
                  maxLength={200}
                  type="text"
                  value={formState.supplier_name}
                  onChange={(e) =>
                    handleFieldChange("supplier_name", e.target.value)
                  }
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-customer-name"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Customer name
                  <ConfidenceChip value={confidence.customer_name} />
                </label>
                <input
                  id="field-customer-name"
                  maxLength={200}
                  type="text"
                  value={formState.customer_name}
                  onChange={(e) =>
                    handleFieldChange("customer_name", e.target.value)
                  }
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-subtotal"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Subtotal
                  <ConfidenceChip value={confidence.subtotal} />
                </label>
                <input
                  id="field-subtotal"
                  type="number"
                  step="any"
                  value={formState.subtotal}
                  onChange={(e) =>
                    handleFieldChange("subtotal", e.target.value)
                  }
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-tax"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Tax
                  <ConfidenceChip value={confidence.tax} />
                </label>
                <input
                  id="field-tax"
                  type="number"
                  step="any"
                  value={formState.tax}
                  onChange={(e) => handleFieldChange("tax", e.target.value)}
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-total"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Total
                  <ConfidenceChip value={confidence.total} />
                </label>
                <input
                  id="field-total"
                  type="number"
                  step="any"
                  value={formState.total}
                  onChange={(e) => handleFieldChange("total", e.target.value)}
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="field-currency"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Currency
                  <ConfidenceChip value={confidence.currency} />
                </label>
                <input
                  id="field-currency"
                  maxLength={3}
                  type="text"
                  value={formState.currency}
                  onChange={(e) =>
                    handleFieldChange("currency", e.target.value)
                  }
                  className="mt-1.5 block h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>
            </div>

            <div className="space-y-3 border-t border-slate-200 pt-5">
              <h4 className="text-sm font-semibold text-slate-900">
                Line items
              </h4>
              {formState.line_items.length > 0 ? (
                <p className="-mt-1 text-xs text-slate-500">
                  Confidence
                  <ConfidenceChip value={confidence.line_items} />
                </p>
              ) : null}
              {formState.line_items.length === 0 ? (
                <p className="text-sm text-slate-600">
                  No line items extracted.
                </p>
              ) : (
                <div className="space-y-3">
                  {formState.line_items.map((item, index) => (
                    <div
                      key={index}
                      className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4 md:grid-cols-12"
                    >
                      <div className="md:col-span-6">
                        <label
                          htmlFor={`line-${index}-description`}
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Description
                        </label>
                        <input
                          id={`line-${index}-description`}
                          type="text"
                          value={item.description}
                          onChange={(e) =>
                            handleLineItemChange(
                              index,
                              "description",
                              e.target.value
                            )
                          }
                          className="mt-1.5 block h-10 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                        />
                      </div>

                      <div className="md:col-span-2">
                        <label
                          htmlFor={`line-${index}-quantity`}
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Quantity
                        </label>
                        <input
                          id={`line-${index}-quantity`}
                          type="number"
                          step="any"
                          value={item.quantity}
                          onChange={(e) =>
                            handleLineItemChange(
                              index,
                              "quantity",
                              e.target.value
                            )
                          }
                          className="mt-1.5 block h-10 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                        />
                      </div>

                      <div className="md:col-span-2">
                        <label
                          htmlFor={`line-${index}-unit-price`}
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Unit price
                        </label>
                        <input
                          id={`line-${index}-unit-price`}
                          type="number"
                          step="any"
                          value={item.unit_price}
                          onChange={(e) =>
                            handleLineItemChange(
                              index,
                              "unit_price",
                              e.target.value
                            )
                          }
                          className="mt-1.5 block h-10 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                        />
                      </div>

                      <div className="md:col-span-2">
                        <label
                          htmlFor={`line-${index}-amount`}
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Amount
                        </label>
                        <input
                          id={`line-${index}-amount`}
                          type="number"
                          step="any"
                          value={item.amount}
                          onChange={(e) =>
                            handleLineItemChange(index, "amount", e.target.value)
                          }
                          className="mt-1.5 block h-10 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {saveMessage ? (
              <div
                role={saveMessage.type === "error" ? "alert" : "status"}
                className={`flex items-center gap-2 rounded-xl border px-4 py-3 text-sm ${
                  saveMessage.type === "success"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                    : "border-red-200 bg-red-50 text-red-900"
                }`}
              >
                {saveMessage.type === "success" ? (
                  <CheckCircleIcon className="h-4 w-4 shrink-0 text-emerald-600" />
                ) : (
                  <AlertCircleIcon className="h-4 w-4 shrink-0 text-red-600" />
                )}
                <span>{saveMessage.text}</span>
              </div>
            ) : null}

            <div className="flex items-center justify-end">
              <button
                type="submit"
                disabled={!isDirty || isSaving}
                className="rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:from-indigo-700 hover:to-violet-700 hover:shadow-md disabled:translate-y-0 disabled:cursor-not-allowed disabled:from-slate-300 disabled:to-slate-300 disabled:text-slate-600 disabled:shadow-none cursor-pointer"
              >
                {isSaving ? "Saving..." : "Save"}
              </button>
            </div>
          </form>
        )}
      </section>

      {doc.status === "DONE" && doc.extracted_fields ? (
        <CrossVerificationPanel
          documentId={doc.id}
          refreshKey={`${doc.corrections.length}-${doc.validation_errors.length}`}
        />
      ) : null}

      <section
        aria-label="Corrections log"
        className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
      >
        <h3 className="text-base font-semibold text-slate-900">
          Corrections log
        </h3>
        {doc.corrections.length === 0 ? (
          <p className="mt-2.5 text-sm text-slate-600">
            No manual corrections yet.
          </p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-100 text-sm">
            {doc.corrections.map((c) => (
              <li
                key={c.id}
                className="flex flex-wrap items-baseline justify-between gap-2 py-2"
              >
                <span className="text-slate-800">
                  <span className="font-semibold">
                    {FIELD_LABELS[c.field] ?? c.field}
                  </span>
                  : <span className="text-slate-500 line-through">{formatAuditValue(c.old_value)}</span>
                  {" → "}
                  <span className="font-medium">{formatAuditValue(c.new_value)}</span>
                </span>
                <span className="text-xs text-slate-500">
                  {formatTimestamp(c.corrected_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section
          aria-label="Raw extracted text"
          className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
        >
          <h3 className="text-base font-semibold text-slate-900">
            Raw extracted text
          </h3>
          {doc.raw_text ? (
            <pre className="mt-3 max-h-72 overflow-auto rounded-xl border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800 whitespace-pre-wrap">
              {doc.raw_text}
            </pre>
          ) : (
            <p className="mt-2.5 text-sm text-slate-600">
              No raw text extracted yet.
            </p>
          )}
        </section>

        <section
          aria-label="Processing history"
          className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
        >
          <h3 className="text-base font-semibold text-slate-900">
            Processing history
          </h3>
          {doc.processing_history.length === 0 ? (
            <p className="mt-2.5 text-sm text-slate-600">
              No processing events recorded yet.
            </p>
          ) : (
            <ol className="mt-3 space-y-3">
              {doc.processing_history.map((entry, idx) => (
                <li
                  key={`${entry.timestamp}-${idx}`}
                  className="rounded-xl border border-slate-200 bg-slate-50/60 px-4 py-3 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <StatusBadge status={entry.status} />
                    <span className="text-xs text-slate-500">
                      {formatTimestamp(entry.timestamp)}
                    </span>
                  </div>
                  <p className="mt-1.5 text-slate-700">{entry.message}</p>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </div>
  );
}
