from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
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

# Placeholder secrets published in this repository. Tokens signed with one of these could be
# forged by anyone, so they are never used: a random secret is generated instead.
INSECURE_SECRETS = frozenset(
    {
        "",
        "doc-intel-dev-secret-change-me",
        "change-this-dev-secret-before-production",
    }
)
GENERATED_SECRET_PATH = BASE_DIR / ".auth_secret"


@lru_cache(maxsize=1)
def _generated_auth_secret() -> str:
    """A random signing secret, created once and kept in backend/.auth_secret (git-ignored),
    so logins survive restarts without anyone having to configure one."""
    try:
        existing = GENERATED_SECRET_PATH.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing
    except OSError:
        pass
    secret = secrets.token_urlsafe(48)
    try:
        GENERATED_SECRET_PATH.write_text(secret, encoding="utf-8")
    except OSError:
        pass  # read-only disk: still secure, tokens just reset on restart
    return secret


def _resolve_auth_secret() -> str:
    configured = os.getenv("DOC_INTEL_AUTH_SECRET", "").strip()
    if configured in INSECURE_SECRETS:
        return _generated_auth_secret()
    return configured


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
    openai_reasoning_effort: str
    openai_timeout_seconds: float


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
        auth_secret=_resolve_auth_secret(),
        token_ttl_seconds=int(
            os.getenv("DOC_INTEL_TOKEN_TTL_SECONDS", "604800")
        ),
        tesseract_cmd=_resolve_tesseract_cmd(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_base_url=os.getenv(
            "OPENAI_BASE_URL", "https://api.openai.com/v1"
        ).rstrip("/"),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-5.4-nano").strip(),
        openai_embedding_model=os.getenv(
            "OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"
        ).strip(),
        # Only sent to reasoning models (gpt-5*, o*). GPT-5.4 nano accepts
        # none (default), low, medium, high, xhigh.
        openai_reasoning_effort=os.getenv("OPENAI_REASONING_EFFORT", "none")
        .strip()
        .lower(),
        openai_timeout_seconds=float(os.getenv("OPENAI_TIMEOUT_SECONDS", "60")),
    )
