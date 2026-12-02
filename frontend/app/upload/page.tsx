"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  AlertCircleIcon,
  ArrowRightIcon,
  UploadCloudIcon,
} from "@/components/Icons";
import { EmptyState, ErrorState, LoadingState } from "@/components/PageStates";
import { StatusBadge } from "@/components/StatusBadge";
import {
  ACCEPTED_EXTENSIONS_LABEL,
  FILE_INPUT_ACCEPT,
  validateUploadFile,
} from "@/lib/file-validation";
import { ApiError, getDocumentStatus, uploadDocument } from "@/lib/api";
import type { DocumentStatus } from "@/lib/types";

const UPLOAD_HISTORY_KEY = "doc-intelligence-upload-items-v3";

interface UploadedItem {
  localId: string;
  documentId: string | null;
  filename: string;
  fileType: string;
  /** Upload % while UPLOADING, then the backend's processing % (0–100). */
  progress: number;
  status: DocumentStatus | "UPLOADING" | "ERROR";
  errorMessage?: string;
}

async function readSavedUploads(): Promise<UploadedItem[]> {
  if (typeof window === "undefined") return [];
  const raw = window.sessionStorage.getItem(UPLOAD_HISTORY_KEY);
  if (!raw) return [];
  const saved = JSON.parse(raw) as UploadedItem[];
  if (!Array.isArray(saved)) return [];

  const refreshed = await Promise.all(
    saved.map(async (item) => {
      if (!item.documentId) return item;
      try {
        const current = await getDocumentStatus(item.documentId);
        return { ...item, progress: current.progress, status: current.status };
      } catch (err) {
        // Document no longer exists for this user (e.g. different account): drop it.
        if (err instanceof ApiError && err.status === 404) return null;
        return item;
      }
    })
  );
  return refreshed.filter((item): item is UploadedItem => item !== null);
}

export default function UploadPage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [items, setItems] = useState<UploadedItem[]>([]);
  const [rejectedMessages, setRejectedMessages] = useState<string[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const handleRetry = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const loaded = await readSavedUploads();
      setItems(loaded);
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? err.message
          : "Could not load uploaded files list."
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    readSavedUploads()
      .then((loaded) => {
        if (!active) return;
        setItems(loaded);
        setLoadError(null);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : "Could not load uploaded files list."
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (isLoading || typeof window === "undefined") return;
    try {
      const persistable = items.filter((item) => item.documentId !== null);
      window.sessionStorage.setItem(
        UPLOAD_HISTORY_KEY,
        JSON.stringify(persistable)
      );
    } catch {
      // Ignore storage write errors in restricted browsers.
    }
  }, [items, isLoading]);

  // Poll any QUEUED or PROCESSING items until they reach DONE or FAILED.
  useEffect(() => {
    const activeItems = items.filter(
      (item) =>
        item.documentId !== null &&
        (item.status === "QUEUED" || item.status === "PROCESSING")
    );
    if (activeItems.length === 0) return;

    const interval = setInterval(() => {
      void (async () => {
        try {
          const updates = await Promise.all(
            activeItems.map(async (item) => ({
              localId: item.localId,
              doc: item.documentId
                ? await getDocumentStatus(item.documentId)
                : null,
            }))
          );

          setItems((prev) =>
            prev.map((item) => {
              const match = updates.find((u) => u.localId === item.localId);
              if (!match?.doc) return item;
              return {
                ...item,
                status: match.doc.status,
                progress: match.doc.progress,
              };
            })
          );
        } catch {
          // Keep existing item status and try again on the next tick.
        }
      })();
    }, 1000);

    return () => clearInterval(interval);
  }, [items]);

  const startUploadForFile = async (
    file: File,
    localId: string
  ) => {
    const updateProgress = (progress: number) => {
      setItems((prev) =>
        prev.map((item) =>
          item.localId === localId ? { ...item, progress } : item
        )
      );
    };

    try {
      const created = await uploadDocument(file, updateProgress);

      setItems((prev) =>
        prev.map((item) =>
          item.localId === localId
            ? {
                ...item,
                documentId: created.id,
                progress: 0,
                status: created.status,
              }
            : item
        )
      );
    } catch (err) {
      setItems((prev) =>
        prev.map((item) =>
          item.localId === localId
            ? {
                ...item,
                status: "ERROR",
                errorMessage:
                  err instanceof Error
                    ? err.message
                    : `Failed to upload ${file.name}.`,
              }
            : item
        )
      );
    }
  };

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;

    const rejections: string[] = [];
    const accepted: Array<{ file: File; fileType: string; localId: string }> =
      [];

    Array.from(fileList).forEach((file, idx) => {
      const result = validateUploadFile(file);
      if (!result.valid || !result.fileType) {
        if (result.error) rejections.push(result.error);
        return;
      }

      accepted.push({
        file,
        fileType: result.fileType,
        localId: `${Date.now()}-${idx}-${file.name}`,
      });
    });

    setRejectedMessages(rejections);

    if (accepted.length === 0) return;

    const newItems: UploadedItem[] = accepted.map(
      ({ file, fileType, localId }) => ({
        localId,
        documentId: null,
        filename: file.name,
        fileType,
        progress: 0,
        status: "UPLOADING",
      })
    );

    setItems((prev) => [...newItems, ...prev]);

    accepted.forEach(({ file, localId }) => {
      void startUploadForFile(file, localId);
    });
  };

  const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.stopPropagation();
    setIsDragging(false);
    handleFiles(event.dataTransfer.files);
  };

  return (
    <AppShell title="Upload">
      <div className="space-y-8">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
            Upload documents
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Upload invoices and receipts for automated extraction. Accepted
            formats: {ACCEPTED_EXTENSIONS_LABEL}.
          </p>
        </div>

        <section aria-label="File upload">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (!isDragging) setIsDragging(true);
            }}
            onDragLeave={(e) => {
              e.preventDefault();
              e.stopPropagation();
              setIsDragging(false);
            }}
            onDrop={handleDrop}
            className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center shadow-xs transition-all duration-200 ${
              isDragging
                ? "border-indigo-600 bg-indigo-50/70"
                : "border-slate-300 bg-white hover:border-indigo-400 hover:shadow-sm"
            }`}
          >
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-50 to-violet-100 text-indigo-600">
              <UploadCloudIcon className="h-7 w-7" />
            </div>

            <p className="mt-4 text-sm font-semibold text-slate-900 sm:text-base">
              Drag and drop files here, or browse from your computer
            </p>
            <p className="mt-1.5 text-xs text-slate-500">
              Multiple files supported ({ACCEPTED_EXTENSIONS_LABEL})
            </p>

            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept={FILE_INPUT_ACCEPT}
              onChange={(e) => {
                handleFiles(e.target.files);
                e.target.value = "";
              }}
              className="sr-only"
              aria-label="Choose files to upload"
            />

            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="mt-5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:from-indigo-700 hover:to-violet-700 hover:shadow-md cursor-pointer"
            >
              Select files
            </button>
          </div>

          {rejectedMessages.length > 0 ? (
            <div
              role="alert"
              className="mt-4 flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-800 shadow-xs"
            >
              <AlertCircleIcon className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
              <div>
                <p className="font-semibold text-red-900">
                  {rejectedMessages.length === 1
                    ? "File rejected before upload"
                    : `${rejectedMessages.length} files rejected before upload`}
                </p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {rejectedMessages.map((msg) => (
                    <li key={msg}>{msg}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : null}
        </section>

        <section aria-label="Uploaded files" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-base font-semibold text-slate-900">
              Uploaded files
            </h3>
            {items.length > 0 ? (
              <Link
                href="/documents"
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-indigo-600 hover:text-indigo-700"
              >
                <span>View all documents</span>
                <ArrowRightIcon className="h-4 w-4" />
              </Link>
            ) : null}
          </div>

          {isLoading ? (
            <LoadingState message="Loading uploaded files..." />
          ) : loadError ? (
            <ErrorState message={loadError} onRetry={() => void handleRetry()} />
          ) : items.length === 0 ? (
            <EmptyState
              message="No documents yet"
              description="Upload one or more invoice or receipt files above to get started."
            />
          ) : (
            <ul className="divide-y divide-slate-200 rounded-2xl border border-slate-200 bg-white shadow-xs">
              {items.map((item) => (
                <li
                  key={item.localId}
                  className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-slate-900">
                        {item.filename}
                      </span>
                      <span className="rounded-lg bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                        {item.fileType}
                      </span>
                    </div>

                    <div className="mt-2.5 flex items-center gap-3">
                      <div className="h-2 w-full max-w-xs overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full transition-all duration-200 ${
                            item.status === "ERROR"
                              ? "bg-red-500"
                              : "bg-gradient-to-r from-indigo-600 to-violet-600"
                          }`}
                          style={{ width: `${item.progress}%` }}
                        />
                      </div>
                      <span className="text-xs font-medium text-slate-500 tabular-nums whitespace-nowrap">
                        {item.status === "UPLOADING"
                          ? `Uploading ${item.progress}%`
                          : item.status === "ERROR"
                            ? "Upload failed"
                            : `Processing ${item.progress}%`}
                      </span>
                    </div>

                    {item.errorMessage ? (
                      <p className="mt-1.5 text-xs text-red-700">
                        {item.errorMessage}
                      </p>
                    ) : null}
                  </div>

                  <div className="flex shrink-0 items-center gap-3">
                    {item.status === "UPLOADING" ? (
                      <span className="inline-flex items-center rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700">
                        Uploading...
                      </span>
                    ) : item.status === "ERROR" ? (
                      <StatusBadge status="FAILED" />
                    ) : (
                      <StatusBadge status={item.status} />
                    )}

                    {item.documentId ? (
                      <Link
                        href={`/documents/${item.documentId}`}
                        className="inline-flex items-center gap-1 text-sm font-semibold text-indigo-600 hover:text-indigo-700 whitespace-nowrap"
                      >
                        <span>Open detail</span>
                        <ArrowRightIcon className="h-3.5 w-3.5" />
                      </Link>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </AppShell>
  );
}
