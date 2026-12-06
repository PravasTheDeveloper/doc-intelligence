"""Measure extraction accuracy, speed and success rate on the labeled dataset.

Runs the real parser/OCR, extractor and validator on every file in data/samples and compares
the result with data/ground_truth.json. It also runs a large-PDF stress test (a generated
1,000-page PDF holding 500 invoices) through the splitter.

    python scripts/evaluate.py                 # local rules; adds GPT model if OPENAI_API_KEY is set
    python scripts/evaluate.py --modes local   # local rules only (free, offline)
    python scripts/evaluate.py --modes llm     # model only

Writes docs/EVALUATION.md with the measured numbers.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.extractor import extract_invoice_fields  # noqa: E402
from app.parser import DocumentParseError, extract_document_text  # noqa: E402
from app.splitter import split_into_invoices  # noqa: E402
from app.validator import validate_extracted_document  # noqa: E402

SAMPLES_DIR = ROOT_DIR / "data" / "samples"
GROUND_TRUTH_PATH = ROOT_DIR / "data" / "ground_truth.json"
EVALUATION_MD_PATH = ROOT_DIR / "docs" / "EVALUATION.md"

EVALUATED_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
    "line_items",
)


def _normalize_str(val: Any) -> str:
    return " ".join(str(val or "").strip().lower().split())


def _field_matches(field: str, predicted: Any, expected: Any) -> bool:
    if field in ("subtotal", "tax", "total"):
        if predicted is None or expected is None:
            return predicted is expected
        return abs(float(predicted) - float(expected)) <= 0.01

    if field == "line_items":
        pred_items = predicted or []
        exp_items = expected or []
        if len(pred_items) != len(exp_items):
            return False
        for p, e in zip(pred_items, exp_items):
            if _normalize_str(p.get("description")) != _normalize_str(e.get("description")):
                return False
            if abs(float(p.get("amount", -1)) - float(e.get("amount", -2))) > 0.01:
                return False
        return True

    return _normalize_str(predicted) == _normalize_str(expected)


def _set_mode(mode: str, api_key: str) -> None:
    # get_settings() reads the environment on every call, so this switches the extractor.
    os.environ["OPENAI_API_KEY"] = api_key if mode == "llm" else ""


def run_dataset(mode: str) -> dict[str, Any]:
    entries = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    done = failed = 0
    durations_by_type: dict[str, list[float]] = defaultdict(list)
    durations: list[float] = []
    failure_causes: dict[str, int] = defaultdict(int)
    field_correct: dict[str, int] = defaultdict(int)
    field_total: dict[str, int] = defaultdict(int)
    modes_used: dict[str, int] = defaultdict(int)
    rows: list[dict[str, Any]] = []

    for entry in entries:
        filename, file_type, gt = entry["filename"], entry["file_type"], entry.get("ground_truth")
        start = time.perf_counter()
        status, reason, extracted, issues = "DONE", "", None, []
        try:
            parsed = extract_document_text(SAMPLES_DIR / filename, file_type)
            extracted = extract_invoice_fields(parsed.raw_text, used_ocr=parsed.used_ocr)
            issues = validate_extracted_document(extracted, raw_text=parsed.raw_text)
            modes_used[extracted.get("extraction_mode", "?")] += 1
            done += 1
        except DocumentParseError as exc:
            status, reason = "FAILED", str(exc)
            failed += 1
            failure_causes["Corrupted / unreadable file" if file_type == "PDF" else "Unreadable document"] += 1
        except Exception as exc:  # noqa: BLE001
            status, reason = "FAILED", f"Unexpected error: {exc}"
            failed += 1
            failure_causes["Unexpected processing error"] += 1

        elapsed = (time.perf_counter() - start) * 1000.0
        durations.append(elapsed)
        durations_by_type[file_type].append(elapsed)

        matched = 0
        missed: list[str] = []
        if gt is not None:
            for field in EVALUATED_FIELDS:
                field_total[field] += 1
                if extracted is not None and _field_matches(field, extracted.get(field), gt.get(field)):
                    field_correct[field] += 1
                    matched += 1
                else:
                    missed.append(field)
        rows.append({
            "filename": filename,
            "file_type": file_type,
            "category": entry["category"],
            "status": status,
            "elapsed_ms": elapsed,
            "matched": f"{matched}/{len(EVALUATED_FIELDS)}" if gt else "N/A",
            "missed": missed,
            "issues": len(issues),
            "mode": (extracted or {}).get("extraction_mode", "—"),
            "reason": reason,
        })

    total = len(entries)
    correct = sum(field_correct.values())
    evaluated = sum(field_total.values())
    return {
        "mode": mode,
        "total": total,
        "done": done,
        "failed": failed,
        "avg_ms": sum(durations) / total if total else 0.0,
        "by_type": {k: sum(v) / len(v) for k, v in sorted(durations_by_type.items())},
        "type_counts": {k: len(v) for k, v in durations_by_type.items()},
        "failure_causes": dict(failure_causes),
        "field_correct": dict(field_correct),
        "field_total": dict(field_total),
        "overall_accuracy": correct / evaluated * 100.0 if evaluated else 0.0,
        "gt_docs": field_total.get("invoice_number", 0),
        "modes_used": dict(modes_used),
        "rows": rows,
    }


def _make_batch_pdf(path: Path, invoices: int, pages_per_invoice: int) -> list[dict[str, Any]]:
    from reportlab.pdfgen import canvas

    truth: list[dict[str, Any]] = []
    c = canvas.Canvas(str(path))
    for i in range(invoices):
        number = f"BATCH-{i + 1:04d}"
        qty = (i % 5) + 1
        unit = 20.0 + (i % 7) * 5
        subtotal = qty * unit
        tax = round(subtotal * 0.1, 2)
        total = round(subtotal + tax, 2)
        truth.append({"invoice_number": number, "total": total})
        for page in range(pages_per_invoice):
            y = 780
            lines = (
                [
                    f"Supplier {i % 13} Healthcare Ltd",
                    f"Invoice No: {number}",
                    "Invoice Date: 2026-11-15",
                    "Bill To: Care Guide Operations",
                    "Currency: USD",
                    "Description | Qty | Unit Price | Amount",
                    f"Medical Supplies Lot {i} | {qty} | {unit:.2f} | {subtotal:.2f}",
                ]
                if page == 0
                else ["(continued) Terms: payment due within 30 days."]
            )
            if page == pages_per_invoice - 1:
                lines += [f"Subtotal: {subtotal:.2f} USD", f"Tax: {tax:.2f} USD", f"Total: {total:.2f} USD"]
            for line in lines:
                c.drawString(72, y, line)
                y -= 20
            c.showPage()
    c.save()
    return truth


def run_large_pdf(mode: str, invoices: int, pages_per_invoice: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "batch.pdf"
        truth = _make_batch_pdf(path, invoices, pages_per_invoice)
        size_mb = path.stat().st_size / 1024 / 1024

        t0 = time.perf_counter()
        parsed = extract_document_text(path, "PDF")
        t_parse = time.perf_counter() - t0

        t1 = time.perf_counter()
        segments = split_into_invoices(parsed.pages)
        t_split = time.perf_counter() - t1

        workers = 4 if mode == "llm" else 1
        t2 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda s: extract_invoice_fields(s.text), segments))
        t_extract = time.perf_counter() - t2

    correct_split = sum(
        1 for seg, gt in zip(segments, truth) if seg.invoice_number == gt["invoice_number"]
    )
    correct_total = sum(
        1
        for res, gt in zip(results, truth)
        if res.get("total") is not None and abs(float(res["total"]) - gt["total"]) <= 0.01
    )
    return {
        "mode": mode,
        "pages": len(parsed.pages),
        "invoices": invoices,
        "size_mb": size_mb,
        "segments": len(segments),
        "correct_split": correct_split,
        "correct_total": correct_total,
        "llm_used": sum(1 for r in results if r.get("extraction_mode") == "llm"),
        "t_parse": t_parse,
        "t_split": t_split,
        "t_extract": t_extract,
        "workers": workers,
    }


def _pct(a: int, b: int) -> str:
    return f"{a / b * 100:.1f}%" if b else "—"


def write_report(dataset: list[dict[str, Any]], large: list[dict[str, Any]], model: str) -> None:
    label = {"local": "Local rules (`local_fallback`)", "llm": f"GPT model (`{model}`)"}
    lines = [
        "# Evaluation Report — Doc Intelligence",
        "",
        "All numbers below were measured by `backend/scripts/evaluate.py`, which runs the real "
        "parser/OCR, extractor and validator. Nothing is estimated.",
        "",
        "## Run Details",
        "",
        "- **Command:** `cd backend && .\\venv\\Scripts\\python.exe scripts/evaluate.py`",
        "- **Dataset:** `data/samples/` + `data/ground_truth.json` — 20 documents (6 digital PDFs, "
        "4 scanned PDFs, 1 PNG + 1 JPG photo, 3 XLSX (one with 2 sheets), 3 CSV, 1 corrupted PDF, "
        "1 poor-quality PNG). 19 have ground truth; the corrupted PDF is expected to fail.",
        f"- **Modes evaluated:** {', '.join(label[d['mode']] for d in dataset)}",
        f"- **OCR:** Tesseract (`{get_settings().tesseract_cmd}`)",
        "- **Caveat:** the dataset was generated by `scripts/generate_samples.py` in a known layout, "
        "so local-rule accuracy here is optimistic; real-world invoices vary more. The GPT model "
        "does not depend on the layout.",
        "",
        "## Summary",
        "",
        "| Metric | " + " | ".join(label[d["mode"]] for d in dataset) + " |",
        "| :--- | " + " | ".join("---:" for _ in dataset) + " |",
        "| Documents evaluated | " + " | ".join(str(d["total"]) for d in dataset) + " |",
        "| Success rate (`DONE`) | " + " | ".join(f"{d['done']} ({_pct(d['done'], d['total'])})" for d in dataset) + " |",
        "| Failure rate (`FAILED`) | " + " | ".join(f"{d['failed']} ({_pct(d['failed'], d['total'])})" for d in dataset) + " |",
        "| Overall field accuracy | " + " | ".join(f"{d['overall_accuracy']:.1f}%" for d in dataset) + " |",
        "| Avg processing time / document | " + " | ".join(f"{d['avg_ms']:.0f} ms" for d in dataset) + " |",
        "| Extraction mode actually used | " + " | ".join(
            ", ".join(f"`{k}` × {v}" for k, v in d["modes_used"].items()) for d in dataset
        ) + " |",
        "",
        "## Per-Field Accuracy (19 documents with ground truth)",
        "",
        "| Field | " + " | ".join(label[d["mode"]] for d in dataset) + " |",
        "| :--- | " + " | ".join("---:" for _ in dataset) + " |",
    ]
    for field in EVALUATED_FIELDS:
        lines.append(
            f"| `{field}` | "
            + " | ".join(
                f"{d['field_correct'].get(field, 0)}/{d['field_total'].get(field, 0)} "
                f"({_pct(d['field_correct'].get(field, 0), d['field_total'].get(field, 0))})"
                for d in dataset
            )
            + " |"
        )

    lines += [
        "",
        "## Average Processing Time by File Type",
        "",
        "| File type | Count | " + " | ".join(label[d["mode"]] for d in dataset) + " |",
        "| :--- | ---: | " + " | ".join("---:" for _ in dataset) + " |",
    ]
    for ftype in dataset[0]["by_type"]:
        lines.append(
            f"| `{ftype}` | {dataset[0]['type_counts'][ftype]} | "
            + " | ".join(f"{d['by_type'][ftype]:.0f} ms" for d in dataset)
            + " |"
        )

    lines += ["", "## Failure Breakdown by Cause", "", "| Mode | Cause | Count |", "| :--- | :--- | ---: |"]
    for d in dataset:
        for cause, count in (d["failure_causes"] or {"None": 0}).items():
            lines.append(f"| {label[d['mode']]} | {cause} | {count} |")

    if large:
        lines += [
            "",
            "## Large PDF Stress Test (multi-invoice batch)",
            "",
            "A generated PDF holding many invoices (2 pages each: header + continuation page) is "
            "parsed, split into invoices by `app/splitter.py`, and every invoice is extracted.",
            "",
            "| Mode | Pages | Invoices | File size | Parse | Split | Extract (workers) | Split correct | Totals correct |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in large:
            lines.append(
                f"| {label[r['mode']]} | {r['pages']} | {r['invoices']} | {r['size_mb']:.1f} MB | "
                f"{r['t_parse']:.1f} s | {r['t_split'] * 1000:.0f} ms | "
                f"{r['t_extract']:.1f} s ({r['workers']}) | "
                f"{r['correct_split']}/{r['invoices']} | {r['correct_total']}/{r['invoices']} |"
            )
        lines += [
            "",
            "Digital pages only: a scanned 1,000-page PDF additionally pays OCR time per page "
            "(about 0.5 s/page on this machine, see the per-type table), roughly 8–9 minutes, "
            "which runs in the background job.",
        ]

    for d in dataset:
        lines += [
            "",
            f"## Per-Document Run Log — {label[d['mode']]}",
            "",
            "| File | Type | Category | Status | Time (ms) | Fields correct | Mode | Notes |",
            "| :--- | :--- | :--- | :--- | ---: | :---: | :--- | :--- |",
        ]
        for r in d["rows"]:
            note = r["reason"] or (
                f"{r['issues']} validation issue(s)"
                + (f"; missed: {', '.join(r['missed'])}" if r["missed"] and r["status"] == "DONE" else "")
            )
            lines.append(
                f"| `{r['filename']}` | {r['file_type']} | {r['category']} | `{r['status']}` | "
                f"{r['elapsed_ms']:.0f} | {r['matched']} | `{r['mode']}` | {note} |"
            )

    EVALUATION_MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    api_key = get_settings().openai_api_key
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--modes",
        default="local,llm" if api_key else "local",
        help="Comma-separated: local, llm (default: local, plus llm when OPENAI_API_KEY is set)",
    )
    parser.add_argument("--large-invoices", type=int, default=500, help="invoices in the local stress PDF")
    parser.add_argument("--large-invoices-llm", type=int, default=50, help="invoices in the GPT stress PDF")
    args = parser.parse_args()
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    if "llm" in modes and not api_key:
        sys.exit("OPENAI_API_KEY is not set in backend/.env; cannot evaluate the llm mode.")

    dataset, large = [], []
    for mode in modes:
        _set_mode(mode, api_key)
        print(f"[{mode}] labeled dataset ...", flush=True)
        dataset.append(run_dataset(mode))
        count = args.large_invoices if mode == "local" else args.large_invoices_llm
        if count > 0:
            print(f"[{mode}] large PDF: {count} invoices / {count * 2} pages ...", flush=True)
            large.append(run_large_pdf(mode, count, 2))

    write_report(dataset, large, get_settings().openai_model)
    for d in dataset:
        print(json.dumps({k: d[k] for k in ("mode", "done", "failed", "overall_accuracy", "avg_ms", "modes_used")}))
    for r in large:
        print(json.dumps({k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}))
    print(f"Wrote {EVALUATION_MD_PATH}")


if __name__ == "__main__":
    main()
