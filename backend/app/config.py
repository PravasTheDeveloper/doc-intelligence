from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

ACCEPTED_EXTENSIONS: dict[str, str] = {
    ".pdf": "PDF",
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".png": "PNG",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".xlsx": "XLSX",
    ".xls": "XLS",
    ".csv": "CSV",
}

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB per file


@dataclass(frozen=True)
class Settings:
    db_path: Path
    storage_dir: Path
    auth_secret: str
    token_ttl_seconds: int
    tesseract_cmd: str
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    openai_embedding_model: str


def _resolve_path(raw: str | None, default_rel: str) -> Path:
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()
    return (BASE_DIR / default_rel).resolve()


def _resolve_tesseract_cmd() -> str:
    configured = os.getenv("DOC_INTEL_TESSERACT_CMD", "").strip()
    if configured:
        return configured
    default_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default_win.exists():
        return str(default_win)
    return "tesseract"


def get_settings() -> Settings:
    return Settings(
        db_path=_resolve_path(
            os.getenv("DOC_INTEL_DB_PATH"), "doc_intelligence.db"
        ),
        storage_dir=_resolve_path(
            os.getenv("DOC_INTEL_STORAGE_DIR"), "storage/uploads"
        ),
        auth_secret=os.getenv(
            "DOC_INTEL_AUTH_SECRET", "doc-intel-dev-secret-change-me"
        ),
        token_ttl_seconds=int(
            os.getenv("DOC_INTEL_TOKEN_TTL_SECONDS", "604800")
        ),
        tesseract_cmd=_resolve_tesseract_cmd(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_base_url=os.getenv(
            "OPENAI_BASE_URL", "https://api.openai.com/v1"
        ).rstrip("/"),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        openai_embedding_model=os.getenv(
            "OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"
        ).strip(),
    )
