from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter

import httpx

from .config import get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")


def get_search_mode() -> str:
    settings = get_settings()
    return (
        "openai_embeddings"
        if settings.openai_api_key
        else "local_similarity_fallback"
    )


def compute_text_embedding(text: str) -> list[float] | None:
    settings = get_settings()
    if not settings.openai_api_key or not text.strip():
        return None

    try:
        resp = httpx.post(
            f"{settings.openai_base_url}/embeddings",
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.openai_embedding_model,
                "input": text[:8000],
            },
            timeout=20.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return [float(x) for x in data["data"][0]["embedding"]]
    except Exception:
        return None


def _cosine_vectors(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _tokenize_with_ngrams(text: str) -> Counter[str]:
    words = TOKEN_RE.findall(text.lower())
    counts: Counter[str] = Counter(words)
    for word in words:
        if len(word) >= 4:
            for i in range(len(word) - 2):
                counts[f"~{word[i:i + 3]}"] += 0.35
    return counts


def _cosine_token_similarity(query: str, doc_text: str) -> float:
    q_vec = _tokenize_with_ngrams(query)
    d_vec = _tokenize_with_ngrams(doc_text)
    if not q_vec or not d_vec:
        return 0.0
    dot = sum(q_vec[k] * d_vec[k] for k in q_vec if k in d_vec)
    norm_q = math.sqrt(sum(v * v for v in q_vec.values()))
    norm_d = math.sqrt(sum(v * v for v in d_vec.values()))
    if norm_q == 0.0 or norm_d == 0.0:
        return 0.0
    return dot / (norm_q * norm_d)


def search_documents(
    conn: sqlite3.Connection,
    query: str,
    semantic: bool = False,
    user_id: str | None = None,
) -> list[sqlite3.Row]:
    """Search documents. When user_id is given, only that user's documents are considered."""
    cleaned = query.strip()
    rows = conn.execute(
        """
        SELECT d.*, e.invoice_number, e.embedding_json
        FROM documents d
        LEFT JOIN extracted_data e ON e.document_id = d.id
        WHERE (? IS NULL OR d.user_id = ?)
        ORDER BY d.created_at DESC
        """,
        (user_id, user_id),
    ).fetchall()

    if not cleaned:
        return rows

    if not semantic:
        q_lower = cleaned.lower()
        return [
            row
            for row in rows
            if q_lower in (row["filename"] or "").lower()
            or q_lower in (row["supplier_name"] or "").lower()
            or q_lower in (row["invoice_number"] or "").lower()
            or q_lower in (row["raw_text"] or "").lower()
        ]

    # Semantic search: embeddings if API key & vectors exist, else local similarity fallback.
    query_vec = compute_text_embedding(cleaned)
    scored: list[tuple[float, sqlite3.Row]] = []

    for row in rows:
        corpus = " ".join(
            part
            for part in (
                row["filename"] or "",
                row["supplier_name"] or "",
                row["invoice_number"] or "",
                row["raw_text"] or "",
            )
            if part
        )
        score = 0.0
        if query_vec and row["embedding_json"]:
            try:
                doc_vec = json.loads(row["embedding_json"])
                score = _cosine_vectors(query_vec, doc_vec)
            except Exception:
                score = _cosine_token_similarity(cleaned, corpus)
        else:
            score = _cosine_token_similarity(cleaned, corpus)

        if score > 0.05:
            scored.append((score, row))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [row for _, row in scored]
