from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import seed_demo_user
from app.db import db_session, init_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_path = tmp_path / "test.db"
    storage_dir = tmp_path / "uploads"
    monkeypatch.setenv("DOC_INTEL_DB_PATH", str(db_path))
    monkeypatch.setenv("DOC_INTEL_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", "test-secret-key")
    init_db(db_path)
    seed_demo_user()
    with TestClient(app) as test_client:
        yield test_client


def test_schema_creates_all_six_tables(client: TestClient) -> None:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        table_names = {row["name"] for row in rows}

    expected = {
        "users",
        "documents",
        "extracted_data",
        "validation_errors",
        "processing_history",
        "corrections",
    }
    assert expected.issubset(table_names)


def test_demo_user_login_and_password_is_hashed(client: TestClient) -> None:
    with db_session() as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE email = ?",
            ("demo@docintelligence.com",),
        ).fetchone()
    assert row is not None
    assert row["password_hash"] != "demo12345"
    assert "$" in row["password_hash"]

    ok_res = client.post(
        "/api/auth/login",
        json={"email": "demo@docintelligence.com", "password": "demo12345"},
    )
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["token"]
    assert body["user"]["email"] == "demo@docintelligence.com"

    bad_res = client.post(
        "/api/auth/login",
        json={"email": "demo@docintelligence.com", "password": "wrong-password"},
    )
    assert bad_res.status_code == 401


def test_signup_creates_user_and_rejects_duplicate(client: TestClient) -> None:
    res = client.post(
        "/api/auth/signup",
        json={
            "name": "Alex Rivera",
            "email": "alex@careguide.test",
            "password": "password123",
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["token"]
    assert data["user"]["name"] == "Alex Rivera"
    assert data["user"]["email"] == "alex@careguide.test"

    dup = client.post(
        "/api/auth/signup",
        json={
            "name": "Alex Rivera",
            "email": "alex@careguide.test",
            "password": "password123",
        },
    )
    assert dup.status_code == 409
