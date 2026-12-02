"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { SearchIcon } from "@/components/Icons";
import { EmptyState, ErrorState, LoadingState } from "@/components/PageStates";
import { NeedsReviewFlag, StatusBadge } from "@/components/StatusBadge";
import { listDocuments, searchDocuments } from "@/lib/api";
import type { DocumentStatus, DocumentSummary } from "@/lib/types";

type StatusFilter = "ALL" | DocumentStatus;

const STATUS_FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: "ALL", label: "All" },
  { value: "QUEUED", label: "Queued" },
  { value: "PROCESSING", label: "Processing" },
  { value: "DONE", label: "Done" },
  { value: "FAILED", label: "Failed" },
];

function formatTotal(total: number | null, currency: string | null): string {
  if (total === null) return "—";
  const formatted = total.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${formatted} ${currency}` : formatted;
}

// Keyword search covers file name, supplier, invoice number and full extracted text;
// semantic search ranks by similarity (embeddings or local fallback).
function fetchDocuments(query: string, semantic: boolean) {
  return query ? searchDocuments(query, semantic) : listDocuments();
}

function DocumentsPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQuery = searchParams.get("q") ?? "";

  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [hasAnyDocuments, setHasAnyDocuments] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [needsReviewOnly, setNeedsReviewOnly] = useState(false);
  const [searchQuery, setSearchQuery] = useState(initialQuery);
  const [debouncedQuery, setDebouncedQuery] = useState(initialQuery.trim());
  const [semantic, setSemantic] = useState(false);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        setSearchQuery(initialQuery);
      }
    });
    return () => {
      active = false;
    };
  }, [initialQuery]);

  // Debounce typing so the backend is queried once the user pauses.
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(searchQuery.trim()), 300);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const applyResults = useCallback(
    (data: DocumentSummary[]) => {
      setDocuments(data);
      if (!debouncedQuery) setHasAnyDocuments(data.length > 0);
      else if (data.length > 0) setHasAnyDocuments(true);
      setError(null);
    },
    [debouncedQuery]
  );

  const loadDocuments = useCallback(async () => {
    applyResults(await fetchDocuments(debouncedQuery, semantic));
  }, [applyResults, debouncedQuery, semantic]);

  const handleRetry = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await loadDocuments();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load documents."
      );
    } finally {
      setIsLoading(false);
    }
  }, [loadDocuments]);

  useEffect(() => {
    let active = true;
    fetchDocuments(debouncedQuery, semantic)
      .then((data) => {
        if (active) applyResults(data);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error ? err.message : "Could not load documents."
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [applyResults, debouncedQuery, semantic]);

  // Know whether the user has any documents at all, so an empty search result
  // shows "no matches" instead of "no documents yet".
  useEffect(() => {
    let active = true;
    listDocuments()
      .then((all) => {
        if (active) setHasAnyDocuments(all.length > 0);
      })
      .catch(() => {
        // The main list load reports errors.
      });
    return () => {
      active = false;
    };
  }, []);

  // Keep list fresh if any document is still QUEUED or PROCESSING.
  useEffect(() => {
    const hasActive = documents.some(
      (doc) => doc.status === "QUEUED" || doc.status === "PROCESSING"
    );
    if (!hasActive) return;

    const timer = setInterval(() => {
      void loadDocuments().catch(() => {
        // Keep existing rows if background refresh fails transiently.
      });
    }, 2000);

    return () => clearInterval(timer);
  }, [documents, loadDocuments]);

  const filteredDocuments = useMemo(
    () =>
      documents.filter((doc) => {
        if (statusFilter !== "ALL" && doc.status !== statusFilter) {
          return false;
        }
        if (needsReviewOnly && !doc.needs_review) {
          return false;
        }
        return true;
      }),
    [documents, statusFilter, needsReviewOnly]
  );

  const hasActiveFilters =
    statusFilter !== "ALL" || needsReviewOnly || searchQuery.trim() !== "";

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
          All documents
        </h2>
        <p className="mt-1 text-sm text-slate-600">
          Browse uploaded invoices and receipts, filter by status, and open any
          document to review extracted fields.
        </p>
      </div>

      <section
        aria-label="Search and filters"
        className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5"
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-12 md:items-end">
          <div className="md:col-span-6">
            <label
              htmlFor="doc-search"
              className="block text-xs font-semibold text-slate-700"
            >
              Search
            </label>
            <div className="relative mt-1.5">
              <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                id="doc-search"
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={
                  semantic
                    ? "Describe what you are looking for"
                    : "Supplier, invoice number, file name, or any text"
                }
                className="block h-11 w-full rounded-xl border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>
          </div>

          <div className="md:col-span-3">
            <label
              htmlFor="status-filter"
              className="block text-xs font-semibold text-slate-700"
            >
              Status
            </label>
            <select
              id="status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
              className="mt-1.5 h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
            >
              {STATUS_FILTERS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-2 md:col-span-3 md:pb-0.5">
            <label className="inline-flex items-center gap-2 text-sm font-medium text-slate-700 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={semantic}
                onChange={(e) => setSemantic(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <span>Semantic search</span>
            </label>
            <label className="inline-flex items-center gap-2 text-sm font-medium text-slate-700 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={needsReviewOnly}
                onChange={(e) => setNeedsReviewOnly(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <span>Needs review only</span>
            </label>
          </div>
        </div>
      </section>

      {isLoading ? (
        <LoadingState message="Loading documents..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void handleRetry()} />
      ) : !hasAnyDocuments && documents.length === 0 ? (
        <EmptyState
          message="No documents yet"
          description="Upload a document on the Upload page to see it here."
        />
      ) : filteredDocuments.length === 0 ? (
        <div className="space-y-4">
          <EmptyState
            message="No documents match your filters"
            description="Adjust your search query or status filters to view documents."
          />
          {hasActiveFilters ? (
            <div className="text-center">
              <button
                type="button"
                onClick={() => {
                  setStatusFilter("ALL");
                  setNeedsReviewOnly(false);
                  setSearchQuery("");
                }}
                className="text-sm font-semibold text-indigo-600 hover:text-indigo-700 cursor-pointer"
              >
                Clear filters
              </button>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-xs">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50/80">
              <tr>
                <th
                  scope="col"
                  className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  File name
                </th>
                <th
                  scope="col"
                  className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  File type
                </th>
                <th
                  scope="col"
                  className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Status
                </th>
                <th
                  scope="col"
                  className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Supplier name
                </th>
                <th
                  scope="col"
                  className="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Total
                </th>
                <th
                  scope="col"
                  className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Review
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {filteredDocuments.map((doc) => (
                <tr
                  key={doc.id}
                  onClick={() => router.push(`/documents/${doc.id}`)}
                  className="transition-colors hover:bg-indigo-50/40 cursor-pointer"
                >
                  <td className="px-4 py-3.5 font-medium text-slate-900">
                    <Link
                      href={`/documents/${doc.id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="text-indigo-600 hover:text-indigo-700 hover:underline"
                    >
                      {doc.filename}
                    </Link>
                  </td>
                  <td className="px-4 py-3.5 text-slate-600 whitespace-nowrap">
                    {doc.file_type}
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap">
                    <StatusBadge status={doc.status} />
                  </td>
                  <td className="px-4 py-3.5 text-slate-700">
                    {doc.supplier_name ?? (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="px-4 py-3.5 text-right font-medium text-slate-900 tabular-nums whitespace-nowrap">
                    {formatTotal(doc.total, doc.currency)}
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap">
                    <NeedsReviewFlag needsReview={doc.needs_review} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function DocumentsPage() {
  return (
    <AppShell title="Documents">
      <Suspense fallback={<LoadingState message="Loading documents..." />}>
        <DocumentsPageContent />
      </Suspense>
    </AppShell>
  );
}
