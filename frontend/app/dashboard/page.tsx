"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  CheckCircleIcon,
  FileTextIcon,
  UploadCloudIcon,
} from "@/components/Icons";
import { EmptyState, ErrorState, LoadingState } from "@/components/PageStates";
import { NeedsReviewFlag, StatusBadge } from "@/components/StatusBadge";
import { listDocuments } from "@/lib/api";
import type { DocumentSummary } from "@/lib/types";

function formatTotal(total: number | null, currency: string | null): string {
  if (total === null) return "—";
  const formatted = total.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${formatted} ${currency}` : formatted;
}

export default function DashboardPage() {
  const router = useRouter();
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    const data = await listDocuments();
    setDocuments(data);
    setError(null);
  }, []);

  const handleRetry = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await loadDocuments();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load dashboard data."
      );
    } finally {
      setIsLoading(false);
    }
  }, [loadDocuments]);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((data) => {
        if (!active) return;
        setDocuments(data);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Could not load dashboard data."
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  // Refresh automatically while any document is still processing.
  useEffect(() => {
    const hasActive = documents.some(
      (doc) => doc.status === "QUEUED" || doc.status === "PROCESSING"
    );
    if (!hasActive) return;

    const timer = setInterval(() => {
      void loadDocuments().catch(() => {
        // Keep current dashboard data on transient refresh failure.
      });
    }, 2000);

    return () => clearInterval(timer);
  }, [documents, loadDocuments]);

  const stats = useMemo(() => {
    const total = documents.length;
    const done = documents.filter((doc) => doc.status === "DONE").length;
    const needsReview = documents.filter((doc) => doc.needs_review).length;
    const failed = documents.filter((doc) => doc.status === "FAILED").length;
    return [
      {
        label: "Total documents",
        value: total,
        icon: FileTextIcon,
        iconClass: "bg-indigo-50 text-indigo-600",
      },
      {
        label: "Processed (DONE)",
        value: done,
        icon: CheckCircleIcon,
        iconClass: "bg-emerald-50 text-emerald-600",
      },
      {
        label: "Needs review",
        value: needsReview,
        icon: AlertTriangleIcon,
        iconClass: "bg-amber-50 text-amber-600",
      },
      {
        label: "Failed",
        value: failed,
        icon: AlertCircleIcon,
        iconClass: "bg-red-50 text-red-600",
      },
    ];
  }, [documents]);

  const recentDocuments = useMemo(() => {
    return [...documents]
      .sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      )
      .slice(0, 5);
  }, [documents]);

  return (
    <AppShell title="Dashboard">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
              Overview
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Track document processing status and jump straight into recent
              invoices.
            </p>
          </div>

          <Link
            href="/upload"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:from-indigo-700 hover:to-violet-700 hover:shadow-md"
          >
            <UploadCloudIcon className="h-4 w-4" />
            <span>Upload</span>
          </Link>
        </div>

        {isLoading ? (
          <LoadingState message="Loading dashboard..." />
        ) : error ? (
          <ErrorState message={error} onRetry={() => void handleRetry()} />
        ) : (
          <>
            <section
              aria-label="Document summary"
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              {stats.map((stat) => {
                const Icon = stat.icon;
                return (
                  <div
                    key={stat.label}
                    className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <span className="text-sm font-medium text-slate-600">
                        {stat.label}
                      </span>
                      <span
                        className={`flex h-10 w-10 items-center justify-center rounded-xl ${stat.iconClass}`}
                      >
                        <Icon className="h-5 w-5" />
                      </span>
                    </div>
                    <p className="mt-3 text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                      {stat.value}
                    </p>
                  </div>
                );
              })}
            </section>

            <section aria-label="Recent documents" className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-base font-semibold text-slate-900">
                  Recent documents
                </h3>
                <Link
                  href="/documents"
                  className="text-sm font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  View all documents
                </Link>
              </div>

              {recentDocuments.length === 0 ? (
                <EmptyState
                  message="No documents yet"
                  description="Upload your first invoice or receipt to see it here."
                />
              ) : (
                <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-xs">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                    <thead className="bg-slate-50/80">
                      <tr>
                        <th
                          scope="col"
                          className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-600"
                        >
                          Filename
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
                          Supplier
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
                      {recentDocuments.map((doc) => (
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
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
