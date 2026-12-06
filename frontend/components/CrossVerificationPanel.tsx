"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AlertCircleIcon, AlertTriangleIcon, CheckCircleIcon } from "./Icons";
import { crossVerifyDocument, listDocuments } from "@/lib/api";
import type {
  CrossCheckStatus,
  CrossVerificationResult,
  DocumentSummary,
  LineItem,
} from "@/lib/types";

const FIELD_LABELS: Record<string, string> = {
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  supplier_name: "Supplier name",
  customer_name: "Customer name",
  subtotal: "Subtotal",
  tax: "Tax",
  total: "Total",
  currency: "Currency",
};

function formatValue(value: string | number | null): string {
  if (value === null || value === "") return "—";
  if (typeof value === "number") {
    return value.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }
  return value;
}

function formatLine(item: LineItem | null): string {
  if (!item) return "—";
  return `${item.quantity} × ${formatValue(item.unit_price)} = ${formatValue(item.amount)}`;
}

function StatusPill({
  status,
  severity,
}: {
  status: CrossCheckStatus;
  severity?: "error" | "warning" | null;
}) {
  if (status === "match") {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700">
        <CheckCircleIcon className="h-3.5 w-3.5" /> Match
      </span>
    );
  }
  if (status === "missing") {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600">
        <AlertTriangleIcon className="h-3.5 w-3.5 text-amber-500" /> Missing
      </span>
    );
  }
  const isError = severity !== "warning";
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-semibold ${
        isError ? "text-red-700" : "text-amber-700"
      }`}
    >
      {isError ? (
        <AlertCircleIcon className="h-3.5 w-3.5" />
      ) : (
        <AlertTriangleIcon className="h-3.5 w-3.5" />
      )}
      Mismatch
    </span>
  );
}

function rowTone(status: CrossCheckStatus, severity?: "error" | "warning" | null) {
  if (status !== "mismatch") return "";
  return severity === "warning" ? "bg-amber-50/60" : "bg-red-50/60";
}

function ResultCard({ result }: { result: CrossVerificationResult }) {
  const isMatch = result.verdict === "MATCH";
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200">
      <div
        className={`flex flex-wrap items-center justify-between gap-2 px-4 py-3 ${
          isMatch ? "bg-emerald-50" : "bg-red-50"
        }`}
      >
        <div className="min-w-0 text-sm">
          <span className="text-slate-600">Compared with </span>
          <Link
            href={`/documents/${result.against_id}`}
            className="font-semibold text-indigo-600 break-all hover:underline"
          >
            {result.against_filename}
          </Link>
          <span className="ml-2 rounded-md bg-white/70 px-1.5 py-0.5 text-xs font-semibold text-slate-700">
            {result.against_file_type}
          </span>
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
            isMatch ? "bg-emerald-600 text-white" : "bg-red-600 text-white"
          }`}
        >
          {isMatch
            ? "MATCH"
            : `MISMATCH · ${result.mismatch_count} difference${result.mismatch_count === 1 ? "" : "s"}`}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
            <tr>
              <th scope="col" className="px-4 py-2 font-semibold">Field</th>
              <th scope="col" className="px-4 py-2 font-semibold">This document</th>
              <th scope="col" className="px-4 py-2 font-semibold">Other document</th>
              <th scope="col" className="px-4 py-2 font-semibold">Result</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {result.fields.map((f) => (
              <tr key={f.field} className={rowTone(f.status, f.severity)}>
                <td className="px-4 py-2 font-medium text-slate-800">
                  {FIELD_LABELS[f.field] ?? f.field}
                </td>
                <td className="px-4 py-2 tabular-nums text-slate-700">{formatValue(f.left)}</td>
                <td className="px-4 py-2 tabular-nums text-slate-700">{formatValue(f.right)}</td>
                <td className="px-4 py-2 whitespace-nowrap">
                  <StatusPill status={f.status} severity={f.severity} />
                </td>
              </tr>
            ))}
            {result.line_items.map((li, idx) => (
              <tr key={`li-${idx}`} className={rowTone(li.status, "error")}>
                <td className="px-4 py-2 text-slate-800">
                  <span className="text-xs font-semibold uppercase text-slate-500">Line · </span>
                  {li.description}
                </td>
                <td className="px-4 py-2 tabular-nums text-slate-700">{formatLine(li.left)}</td>
                <td className="px-4 py-2 tabular-nums text-slate-700">{formatLine(li.right)}</td>
                <td className="px-4 py-2 whitespace-nowrap">
                  <StatusPill status={li.status} severity="error" />
                  {li.status === "mismatch" ? (
                    <span className="ml-1.5 text-xs text-slate-500">
                      ({li.differences.join(", ")})
                    </span>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

interface CrossVerificationPanelProps {
  documentId: string;
  /** Changes when the document is corrected, so results are recomputed. */
  refreshKey: string;
}

export function CrossVerificationPanel({
  documentId,
  refreshKey,
}: CrossVerificationPanelProps) {
  const [autoResults, setAutoResults] = useState<CrossVerificationResult[] | null>(null);
  const [candidates, setCandidates] = useState<DocumentSummary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [manualResult, setManualResult] = useState<CrossVerificationResult | null>(null);
  const [isComparing, setIsComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Copies of the same invoice (same invoice number) are found and compared automatically.
  useEffect(() => {
    let active = true;
    crossVerifyDocument(documentId)
      .then((results) => {
        if (active) setAutoResults(results);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Cross-verification failed.");
        }
      });
    return () => {
      active = false;
    };
  }, [documentId, refreshKey]);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((docs) => {
        if (!active) return;
        // A file that was split into invoices has no fields of its own; its invoices are listed.
        const splitParents = new Set(docs.map((d) => d.parent_id).filter(Boolean));
        setCandidates(
          docs.filter(
            (d) => d.id !== documentId && d.status === "DONE" && !splitParents.has(d.id)
          )
        );
      })
      .catch(() => {
        // The dropdown stays empty; automatic results still show.
      });
    return () => {
      active = false;
    };
  }, [documentId]);

  // Re-run a manual comparison after this document is corrected.
  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    crossVerifyDocument(documentId, selectedId)
      .then((results) => {
        if (active) setManualResult(results[0] ?? null);
      })
      .catch(() => {
        // Keep the previous manual result; the compare button reports errors.
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only on correction, not on selection change
  }, [refreshKey]);

  const handleCompare = async () => {
    if (!selectedId) return;
    setIsComparing(true);
    setError(null);
    try {
      const results = await crossVerifyDocument(documentId, selectedId);
      setManualResult(results[0] ?? null);
    } catch (err) {
      setManualResult(null);
      setError(err instanceof Error ? err.message : "Cross-verification failed.");
    } finally {
      setIsComparing(false);
    }
  };

  const autoIds = new Set((autoResults ?? []).map((r) => r.against_id));
  const showManual = manualResult && !autoIds.has(manualResult.against_id);

  return (
    <section
      aria-label="Cross-verification"
      className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6"
    >
      <h3 className="text-base font-semibold text-slate-900">Cross-verification</h3>
      <p className="mt-1 text-sm text-slate-600">
        Compares this invoice with other copies of it (for example the PDF against its Excel
        export). Copies with the same invoice number are checked automatically.
      </p>

      <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label
            htmlFor="cross-verify-target"
            className="block text-xs font-semibold text-slate-700"
          >
            Compare with another document
          </label>
          <select
            id="cross-verify-target"
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="mt-1.5 h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
          >
            <option value="">Select a processed document…</option>
            {candidates.map((d) => (
              <option key={d.id} value={d.id}>
                {d.filename} ({d.file_type}
                {d.invoice_number ? ` · ${d.invoice_number}` : ""})
              </option>
            ))}
          </select>
        </div>
        <button
          type="button"
          disabled={!selectedId || isComparing}
          onClick={() => void handleCompare()}
          className="h-11 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:from-indigo-700 hover:to-violet-700 disabled:cursor-not-allowed disabled:from-slate-300 disabled:to-slate-300 disabled:text-slate-600 cursor-pointer"
        >
          {isComparing ? "Comparing..." : "Compare"}
        </button>
      </div>

      {error ? (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          <AlertCircleIcon className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-4 space-y-4">
        {autoResults === null && !error ? (
          <p className="text-sm text-slate-500">Looking for other copies of this invoice…</p>
        ) : null}
        {autoResults !== null && autoResults.length === 0 && !showManual ? (
          <p className="text-sm text-slate-600">
            No other document carries this invoice number. Pick one above to compare manually.
          </p>
        ) : null}
        {showManual && manualResult ? <ResultCard result={manualResult} /> : null}
        {(autoResults ?? []).map((r) => (
          <ResultCard key={r.against_id} result={r} />
        ))}
      </div>
    </section>
  );
}
