from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.extractor import extract_invoice_fields  # noqa: E402
from app.parser import DocumentParseError, extract_document_text  # noqa: E402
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


def run_evaluation() -> dict[str, Any]:
    entries = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    total_docs = len(entries)

    done_count = 0
    failed_count = 0
    durations_all: list[float] = []
    durations_by_type: dict[str, list[float]] = defaultdict(list)
    failure_causes: dict[str, int] = defaultdict(int)
    field_correct: dict[str, int] = defaultdict(int)
    field_total: dict[str, int] = defaultdict(int)
    per_doc_rows: list[dict[str, Any]] = []

    for entry in entries:
        filename = entry["filename"]
        file_type = entry["file_type"]
        gt = entry.get("ground_truth")
        file_path = SAMPLES_DIR / filename

        start = time.perf_counter()
        status = "DONE"
        failure_reason = ""
        extracted: dict[str, Any] | None = None
        validation_count = 0

        try:
            parsed = extract_document_text(file_path, file_type)
            extracted = extract_invoice_fields(parsed.raw_text, used_ocr=parsed.used_ocr)
            issues = validate_extracted_document(extracted, raw_text=parsed.raw_text)
            validation_count = len(issues)
            done_count += 1
        except DocumentParseError as exc:
            status = "FAILED"
            failure_reason = str(exc)
            failed_count += 1
            cause_key = "Corrupted / unreadable PDF stream" if file_type == "PDF" else "Unreadable document"
            failure_causes[cause_key] += 1
        except Exception as exc:
            status = "FAILED"
            failure_reason = f"Unexpected error: {exc}"
            failed_count += 1
            failure_causes["Unexpected processing error"] += 1

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        durations_all.append(elapsed_ms)
        durations_by_type[file_type].append(elapsed_ms)

        matched_fields = 0
        if gt is not None:
            for field in EVALUATED_FIELDS:
                field_total[field] += 1
                if extracted is not None and _field_matches(field, extracted.get(field), gt.get(field)):
                    field_correct[field] += 1
                    matched_fields += 1

        per_doc_rows.append(
            {
                "filename": filename,
                "file_type": file_type,
                "category": entry["category"],
                "status": status,
                "elapsed_ms": elapsed_ms,
                "matched_fields": f"{matched_fields}/{len(EVALUATED_FIELDS)}" if gt else "N/A",
                "validation_issues": validation_count,
                "failure_reason": failure_reason,
            }
        )

    avg_ms = sum(durations_all) / total_docs if total_docs else 0.0
    success_rate = (done_count / total_docs * 100.0) if total_docs else 0.0
    failure_rate = (failed_count / total_docs * 100.0) if total_docs else 0.0

    # Build docs/EVALUATION.md from strictly measured numbers
    lines = [
        "# Evaluation Report — Doc Intelligence",
        "",
        "Measured by running the real extraction, OCR, and validation pipeline across the labeled dataset.",
        "",
        "## Run Details",
        "",
        "- **Command used:** `cd backend && .\\venv\\Scripts\\python.exe scripts/evaluate.py`",
        f"- **Dataset path:** `data/samples/` & `data/ground_truth.json`",
        f"- **Dataset size:** {total_docs} documents (10 PDFs [6 digital, 4 scanned], 2 images [PNG, JPG], 3 Excel [.xlsx, one 2-sheet], 3 CSVs, 1 corrupted PDF, 1 poor-quality PNG)",
        f"- **Extraction mode:** `{extracted_mode}`"
        if (extracted_mode := "local_fallback")
        else "",
        "",
        "## Overall Results",
        "",
        "| Metric | Measured Value |",
        "| :--- | :--- |",
        f"| Total documents evaluated | {total_docs} |",
        f"| Completed (`DONE`) | {done_count} ({success_rate:.1f}%) |",
        f"| Failed (`FAILED`) | {failed_count} ({failure_rate:.1f}%) |",
        f"| Average processing time per document | {avg_ms:.1f} ms |",
        "",
        "## Per-Field Extraction Accuracy (over 19 valid ground-truth documents)",
        "",
        "| Field | Exact Matches | Total Evaluated | Accuracy |",
        "| :--- | ---: | ---: | ---: |",
    ]

    for field in EVALUATED_FIELDS:
        corr = field_correct[field]
        tot = field_total[field]
        acc = (corr / tot * 100.0) if tot else 0.0
        lines.append(f"| `{field}` | {corr} | {tot} | {acc:.1f}% |")

    lines.extend(
        [
            "",
            "## Average Processing Time by Document Type",
            "",
            "| File Type | Count | Avg Time (ms) |",
            "| :--- | ---: | ---: |",
        ]
    )
    for ftype in sorted(durations_by_type.keys()):
        times = durations_by_type[ftype]
        lines.append(
            f"| `{ftype}` | {len(times)} | {sum(times) / len(times):.1f} ms |"
        )

    lines.extend(
        [
            "",
            "## Failure Breakdown by Cause",
            "",
            "| Cause | Count | Share of Failures |",
            "| :--- | ---: | ---: |",
        ]
    )
    if failure_causes:
        for cause, cnt in failure_causes.items():
            share = (cnt / failed_count * 100.0) if failed_count else 0.0
            lines.append(f"| {cause} | {cnt} | {share:.1f}% |")
    else:
        lines.append("| None | 0 | 0.0% |")

    lines.extend(
        [
            "",
            "## Per-Document Run Log",
            "",
            "| File | Type | Category | Status | Time (ms) | Field Match | Notes |",
            "| :--- | :--- | :--- | :--- | ---: | :---: | :--- |",
        ]
    )
    for r in per_doc_rows:
        note = r["failure_reason"] if r["failure_reason"] else f"{r['validation_issues']} validation issue(s)"
        lines.append(
            f"| `{r['filename']}` | {r['file_type']} | {r['category']} | `{r['status']}` | "
            f"{r['elapsed_ms']:.1f} | {r['matched_fields']} | {note} |"
        )

    EVALUATION_MD_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVALUATION_MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "total_docs": total_docs,
        "done": done_count,
        "failed": failed_count,
        "avg_ms": avg_ms,
    }


if __name__ == "__main__":
    summary = run_evaluation()
    print(json.dumps(summary, indent=2))
