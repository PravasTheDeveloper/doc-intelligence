import Link from "next/link";
import {
  ArrowRightIcon,
  CheckCircleIcon,
  EditHistoryIcon,
  FileTextIcon,
  ScanIcon,
  SearchIcon,
  ShieldCheckIcon,
  SparklesIcon,
  UploadCloudIcon,
} from "@/components/Icons";
import { LandingNav } from "@/components/LandingNav";
import { StatusBadge } from "@/components/StatusBadge";
import {
  LANDING_SAMPLE_PREVIEW,
  LANDING_SAMPLE_STATS,
} from "@/lib/sample-data";

const FEATURES = [
  {
    title: "Multi-format upload",
    description:
      "Upload single or batched invoices and receipts in PDF, JPG, PNG, TIFF, XLSX, XLS, and CSV formats.",
    icon: UploadCloudIcon,
  },
  {
    title: "OCR for scanned documents",
    description:
      "Read text reliably from scanned paper receipts and image documents into clean raw text.",
    icon: ScanIcon,
  },
  {
    title: "AI extraction",
    description:
      "Capture invoice number, invoice date, supplier, customer, subtotal, tax, total, currency, and line items.",
    icon: SparklesIcon,
  },
  {
    title: "Automatic validation",
    description:
      "Flag missing fields, mismatched totals, duplicate entries, and processing failures for quick review.",
    icon: ShieldCheckIcon,
  },
  {
    title: "Keyword + semantic search",
    description:
      "Locate any document quickly by supplier name, invoice number, or file name.",
    icon: SearchIcon,
  },
  {
    title: "Manual corrections with history",
    description:
      "Edit extracted invoice values directly in a structured form while tracking processing history.",
    icon: EditHistoryIcon,
  },
];

const STEPS = [
  {
    step: "01",
    title: "Upload documents",
    description:
      "Drag and drop PDFs, scanned images, Excel spreadsheets, or CSV files in one batch.",
    icon: UploadCloudIcon,
  },
  {
    step: "02",
    title: "AI extracts & validates",
    description:
      "Structured invoice fields and line items are extracted and checked automatically for discrepancies.",
    icon: SparklesIcon,
  },
  {
    step: "03",
    title: "Search, review & correct",
    description:
      "Filter documents needing review, inspect warnings, update fields, and save verified totals.",
    icon: CheckCircleIcon,
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen flex flex-col bg-white text-slate-900">
      <LandingNav />

      <main className="flex-1">
        {/* Hero */}
        <section className="relative overflow-hidden bg-gradient-to-b from-indigo-50/60 via-white to-white py-14 sm:py-20">
          <div className="mx-auto grid max-w-6xl grid-cols-1 items-center gap-10 px-4 sm:px-6 lg:grid-cols-12 lg:gap-12">
            <div className="lg:col-span-6">
              <div className="inline-flex items-center gap-2 rounded-full border border-indigo-200 bg-indigo-50 px-3.5 py-1 text-xs font-semibold text-indigo-700">
                <SparklesIcon className="h-3.5 w-3.5" />
                <span>AI-Powered Document Intelligence</span>
              </div>

              <h1 className="mt-5 text-3xl font-bold tracking-tight text-slate-900 sm:text-5xl sm:leading-[1.12]">
                Turn piles of invoices into searchable data in seconds
              </h1>

              <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-600 sm:text-lg">
                Extract structured fields and line items from PDFs, scanned
                images, Excel workbooks, and CSV files—with automatic validation
                and fast manual review.
              </p>

              <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
                <Link
                  href="/login"
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-6 py-3.5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:from-indigo-700 hover:to-violet-700 hover:shadow-md"
                >
                  <span>Upload a document</span>
                  <ArrowRightIcon className="h-4 w-4" />
                </Link>
                <a
                  href="#how-it-works"
                  className="inline-flex items-center justify-center rounded-xl border border-slate-200 bg-white px-6 py-3.5 text-sm font-semibold text-slate-700 shadow-xs transition-all duration-200 hover:-translate-y-0.5 hover:border-slate-300 hover:bg-slate-50"
                >
                  See how it works
                </a>
              </div>
            </div>

            {/* Hero Visual: Sample Invoice Preview Panel */}
            <div className="lg:col-span-6">
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-md transition-all duration-200 hover:shadow-lg sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                      <FileTextIcon className="h-4 w-4" />
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-slate-900">
                        {LANDING_SAMPLE_PREVIEW.filename}
                      </p>
                      <p className="text-xs text-slate-500">
                        Sample extracted preview · {LANDING_SAMPLE_PREVIEW.file_type}
                      </p>
                    </div>
                  </div>
                  <StatusBadge status={LANDING_SAMPLE_PREVIEW.status} />
                </div>

                <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-slate-100 bg-slate-50/70 p-3">
                    <p className="text-xs font-medium text-slate-500">
                      Invoice number
                    </p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">
                      {LANDING_SAMPLE_PREVIEW.invoice_number}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-100 bg-slate-50/70 p-3">
                    <p className="text-xs font-medium text-slate-500">
                      Invoice date
                    </p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">
                      {LANDING_SAMPLE_PREVIEW.invoice_date}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-100 bg-slate-50/70 p-3 sm:col-span-2">
                    <p className="text-xs font-medium text-slate-500">
                      Supplier
                    </p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">
                      {LANDING_SAMPLE_PREVIEW.supplier_name}
                    </p>
                  </div>
                </div>

                <div className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50/50 p-4">
                  <div className="flex items-center justify-between text-xs text-slate-600">
                    <span>Subtotal ({LANDING_SAMPLE_PREVIEW.line_items_count} line items)</span>
                    <span className="font-medium text-slate-900 tabular-nums">
                      {LANDING_SAMPLE_PREVIEW.subtotal}
                    </span>
                  </div>
                  <div className="mt-1.5 flex items-center justify-between text-xs text-slate-600">
                    <span>Tax</span>
                    <span className="font-medium text-slate-900 tabular-nums">
                      {LANDING_SAMPLE_PREVIEW.tax}
                    </span>
                  </div>
                  <div className="mt-2.5 flex items-center justify-between border-t border-indigo-200/60 pt-2.5 text-sm font-bold text-slate-900">
                    <span>Total extracted</span>
                    <span className="text-indigo-700 tabular-nums">
                      {LANDING_SAMPLE_PREVIEW.total}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Stats strip */}
        <section
          aria-label="Sample metrics"
          className="border-y border-slate-200 bg-white py-10"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="grid grid-cols-2 gap-6 lg:grid-cols-4">
              {LANDING_SAMPLE_STATS.map((stat) => (
                <div
                  key={stat.label}
                  className="rounded-2xl border border-slate-100 bg-slate-50/60 p-5 text-center"
                >
                  <p className="text-2xl font-bold tracking-tight text-indigo-600 sm:text-3xl">
                    {stat.value}
                  </p>
                  <p className="mt-1 text-xs font-medium text-slate-600 sm:text-sm">
                    {stat.label}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Features grid */}
        <section id="features" className="bg-slate-50 py-16 sm:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="mx-auto max-w-2xl text-center">
              <h2 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
                Everything needed for invoice &amp; receipt intelligence
              </h2>
              <p className="mt-3 text-base text-slate-600">
                Built to turn messy multi-format billing files into validated,
                editable records.
              </p>
            </div>

            <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((feature) => {
                const Icon = feature.icon;
                return (
                  <div
                    key={feature.title}
                    className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md"
                  >
                    <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-50 to-violet-100 text-indigo-600">
                      <Icon className="h-5 w-5" />
                    </div>
                    <h3 className="mt-4 text-base font-semibold text-slate-900">
                      {feature.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-slate-600">
                      {feature.description}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="bg-white py-16 sm:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="mx-auto max-w-2xl text-center">
              <h2 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
                How it works
              </h2>
              <p className="mt-3 text-base text-slate-600">
                Three simple steps from raw file upload to verified invoice
                data.
              </p>
            </div>

            <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-3">
              {STEPS.map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.step}
                    className="rounded-2xl border border-slate-200 bg-slate-50/50 p-6 shadow-xs transition-all duration-200 hover:-translate-y-0.5 hover:bg-white hover:shadow-md"
                  >
                    <div className="flex items-center justify-between">
                      <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white">
                        <Icon className="h-5 w-5" />
                      </span>
                      <span className="text-sm font-bold text-indigo-600">
                        Step {item.step}
                      </span>
                    </div>
                    <h3 className="mt-5 text-base font-semibold text-slate-900">
                      {item.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-slate-600">
                      {item.description}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Final CTA */}
        <section className="bg-gradient-to-r from-indigo-600 to-violet-600 py-14 text-white sm:py-16">
          <div className="mx-auto flex max-w-4xl flex-col items-center px-4 text-center sm:px-6">
            <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">
              Start processing your documents today
            </h2>
            <p className="mt-3 max-w-xl text-sm text-indigo-100 sm:text-base">
              Create a demo account or sign in to upload invoices, inspect
              validation checks, and review extracted fields.
            </p>
            <Link
              href="/signup"
              className="mt-7 inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3.5 text-sm font-semibold text-indigo-700 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:bg-indigo-50 hover:shadow-md"
            >
              <span>Get started</span>
              <ArrowRightIcon className="h-4 w-4" />
            </Link>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-200 bg-white py-10">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 sm:px-6 md:flex-row md:items-center md:justify-between">
          <div>
            <div className="flex items-center gap-2 text-base font-bold text-slate-900">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-white">
                <FileTextIcon className="h-4 w-4" />
              </span>
              <span>Doc Intelligence</span>
            </div>
            <p className="mt-2 max-w-md text-xs text-slate-500">
              AI-powered invoice and receipt extraction for PDFs, scanned
              images, Excel, and CSV files.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-5 text-sm text-slate-600">
            <a href="#features" className="hover:text-indigo-600">
              Features
            </a>
            <a href="#how-it-works" className="hover:text-indigo-600">
              How it works
            </a>
            <Link href="/login" className="hover:text-indigo-600">
              Log in
            </Link>
            <Link href="/signup" className="hover:text-indigo-600">
              Sign up
            </Link>
          </div>
        </div>
        <div className="mx-auto mt-6 max-w-6xl border-t border-slate-100 px-4 pt-6 text-xs text-slate-500 sm:px-6">
          © 2026 Doc Intelligence. Care Guide AI Engineer Assessment.
        </div>
      </footer>
    </div>
  );
}
