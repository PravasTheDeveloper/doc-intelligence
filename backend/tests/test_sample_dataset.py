from __future__ import annotations

import json
from pathlib import Path

from app.extractor import extract_invoice_fields
from app.parser import DocumentParseError, extract_document_text

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SAMPLES_DIR = ROOT_DIR / "data" / "samples"
GROUND_TRUTH_PATH = ROOT_DIR / "data" / "ground_truth.json"


def test_labeled_dataset_structure_and_pipeline() -> None:
    assert GROUND_TRUTH_PATH.exists()
    entries = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    assert len(entries) == 20

    categories = [e["category"] for e in entries]
    assert categories.count("digital_pdf") + categories.count("scanned_pdf") == 10
    assert categories.count("image") == 2
    assert categories.count("excel") == 3
    assert categories.count("csv") == 3
    assert categories.count("corrupted_pdf") == 1
    assert categories.count("poor_quality_image") == 1

    for entry in entries:
        path = SAMPLES_DIR / entry["filename"]
        assert path.exists()
        if entry["expected_status"] == "FAILED":
            try:
                extract_document_text(path, entry["file_type"])
                assert False, "Expected corrupted PDF to raise DocumentParseError"
            except DocumentParseError:
                pass
        else:
            parsed = extract_document_text(path, entry["file_type"])
            extracted = extract_invoice_fields(parsed.raw_text, used_ocr=parsed.used_ocr)
            gt = entry["ground_truth"]
            assert extracted["invoice_number"] == gt["invoice_number"]
            assert abs(extracted["total"] - gt["total"]) <= 0.01
