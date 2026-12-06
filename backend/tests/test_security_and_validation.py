from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.auth import seed_demo_user
from app.db import db_session, init_db
from app.main import app
from app.validator import validate_extracted_document

DEMO = {"email": "demo@docintelligence.com", "password": "demo12345"}

INVOICE_CSV = (
    "Supplier,Northstar Medical Supplies Ltd.\n"
    "Invoice No,INV-2116\n"
    "Invoice Date,2026-11-26\n"
    "Bill To,Care Guide Clinic\n"
    "Currency,USD\n"
    "Description,Quantity,Unit Price,Amount\n"
    "Diagnostic Reagent Kit,2.0,145.0,290.0\n"
    "Sterile Examination Gloves,2.0,24.0,48.0\n"
    "Subtotal,338.0\n"
    "Tax,33.8\n"
    "Total,371.8\n"
).encode()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "sec.db"
    monkeypatch.setenv("DOC_INTEL_DB_PATH", str(db_path))
    monkeypatch.setenv("DOC_INTEL_STORAGE_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", "a-test-secret-that-is-long-enough-123456")
    init_db(db_path)
    seed_demo_user()
    with TestClient(app) as c:
        yield c


def _login(c: TestClient) -> dict[str, str]:
    token = c.post("/api/auth/login", json=DEMO).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _upload_invoice(c: TestClient, headers: dict[str, str], name: str = "inv.csv") -> str:
    doc_id = c.post(
        "/api/documents/upload", headers=headers, files=[("files", (name, INVOICE_CSV, "text/csv"))]
    ).json()[0]["id"]
    assert c.get(f"/api/documents/{doc_id}", headers=headers).json()["status"] == "DONE"
    return doc_id


def _forge_token(secret: str, user_id: str) -> str:
    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    payload = b64(json.dumps({"sub": user_id, "exp": int(time.time()) + 3600}).encode())
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{b64(sig)}"


# ---------------------------------------------------------------- token secret


@pytest.mark.parametrize("value", ["", "change-this-dev-secret-before-production"])
def test_public_placeholder_secret_is_never_used(tmp_path, monkeypatch, value) -> None:
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", value)
    monkeypatch.setattr(config, "GENERATED_SECRET_PATH", tmp_path / ".auth_secret")
    config._generated_auth_secret.cache_clear()
    try:
        secret = config.get_settings().auth_secret
        assert secret != value and len(secret) >= 32
        # Persisted, so logins survive a restart.
        assert (tmp_path / ".auth_secret").read_text(encoding="utf-8") == secret
    finally:
        config._generated_auth_secret.cache_clear()


def test_token_forged_with_placeholder_secret_is_rejected(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "forge.db"
    monkeypatch.setenv("DOC_INTEL_DB_PATH", str(db_path))
    monkeypatch.setenv("DOC_INTEL_AUTH_SECRET", "change-this-dev-secret-before-production")
    monkeypatch.setattr(config, "GENERATED_SECRET_PATH", tmp_path / ".auth_secret")
    config._generated_auth_secret.cache_clear()
    try:
        init_db(db_path)
        seed_demo_user()
        with TestClient(app) as c:
            forged = _forge_token("change-this-dev-secret-before-production", "user-demo-1")
            r = c.get("/api/documents", headers={"Authorization": f"Bearer {forged}"})
            assert r.status_code == 401
            assert c.get("/api/documents", headers=_login(c)).status_code == 200
    finally:
        config._generated_auth_secret.cache_clear()


def test_tampered_and_expired_tokens_are_rejected(client) -> None:
    good = client.post("/api/auth/login", json=DEMO).json()["token"]
    payload, sig = good.split(".")
    tampered = f"{payload[:-2]}AA.{sig}"
    expired = _forge_token("a-test-secret-that-is-long-enough-123456", "user-demo-1")
    expired_payload = base64.urlsafe_b64encode(
        json.dumps({"sub": "user-demo-1", "exp": int(time.time()) - 5}).encode()
    ).rstrip(b"=").decode()
    expired_sig = hmac.new(
        b"a-test-secret-that-is-long-enough-123456", expired_payload.encode(), hashlib.sha256
    ).digest()
    expired = f"{expired_payload}.{base64.urlsafe_b64encode(expired_sig).rstrip(b'=').decode()}"
    for token in (tampered, expired, "garbage", ""):
        r = client.get("/api/documents", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401


# ---------------------------------------------------------------- login / signup


def test_login_is_locked_after_repeated_wrong_passwords(client) -> None:
    for _ in range(5):
        assert client.post("/api/auth/login", json={**DEMO, "password": "wrong-pass"}).status_code == 401
    locked = client.post("/api/auth/login", json=DEMO)  # even the right password waits
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > 0
    # Another account from the same address is not locked.
    client.post("/api/auth/signup", json={"name": "Other", "email": "o@x.com", "password": "password123"})
    assert client.post("/api/auth/login", json={"email": "o@x.com", "password": "password123"}).status_code == 200


def test_successful_login_resets_failure_count(client) -> None:
    for _ in range(4):
        client.post("/api/auth/login", json={**DEMO, "password": "wrong-pass"})
    assert client.post("/api/auth/login", json=DEMO).status_code == 200
    for _ in range(4):
        client.post("/api/auth/login", json={**DEMO, "password": "wrong-pass"})
    assert client.post("/api/auth/login", json=DEMO).status_code == 200


def test_unknown_email_and_wrong_password_look_identical(client) -> None:
    a = client.post("/api/auth/login", json={"email": "nobody@x.com", "password": "whatever1"})
    b = client.post("/api/auth/login", json={**DEMO, "password": "whatever1"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_signup_input_validation(client) -> None:
    ok = client.post(
        "/api/auth/signup",
        json={"name": "  Ada\x00\n Lovelace ", "email": " ADA@Example.COM ", "password": "password123"},
    )
    assert ok.status_code == 201
    assert ok.json()["user"] == {**ok.json()["user"], "name": "Ada Lovelace", "email": "ada@example.com"}
    # Same email in another case is a duplicate.
    dup = client.post("/api/auth/signup", json={"name": "A", "email": "ada@example.com", "password": "password123"})
    assert dup.status_code == 409

    bad = [
        {"name": "", "email": "a@b.co", "password": "password123"},
        {"name": "\x00\x01", "email": "a@b.co", "password": "password123"},
        {"name": "A", "email": "not-an-email", "password": "password123"},
        {"name": "A", "email": "a" * 250 + "@b.co", "password": "password123"},
        {"name": "A", "email": "a@b.co", "password": "short"},
        {"name": "A", "email": "a@b.co", "password": "         "},
        {"name": "A", "email": "a@b.co", "password": "x" * 129},
    ]
    for body in bad:
        assert client.post("/api/auth/signup", json=body).status_code == 422, body


def test_signup_is_rate_limited(client) -> None:
    for i in range(10):
        r = client.post("/api/auth/signup", json={"name": "U", "email": f"u{i}@x.com", "password": "password123"})
        assert r.status_code == 201
    r = client.post("/api/auth/signup", json={"name": "U", "email": "u99@x.com", "password": "password123"})
    assert r.status_code == 429


def test_security_headers(client) -> None:
    r = client.post("/api/auth/login", json=DEMO)
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
    assert r.headers["Cache-Control"] == "no-store"


# ---------------------------------------------------------------- corrections (PATCH)

BAD_PATCHES = [
    ({"total": "NaN"}, "finite"),
    ({"total": "Infinity"}, "finite"),
    ({"total": True}, "number"),
    ({"total": "abc"}, "number"),
    ({"total": 1e13}, "too large"),
    ({"total": [1]}, "number"),
    ({"invoice_date": "2026-02-30"}, "real calendar date"),
    ({"invoice_date": "12/01/2026"}, "YYYY-MM-DD"),
    ({"currency": "Dollars"}, "3 characters"),
    ({"currency": "U1D"}, "3-letter"),
    ({"supplier_name": "x" * 201}, "200 characters"),
    ({"supplier_name": 123}, "text"),
    ({"invoice_number": {"a": 1}}, "text"),
    ({"line_items": "x"}, "list"),
    ({"line_items": [5]}, "object"),
    ({"line_items": [{"description": "Gloves"}]}, "quantity is required"),
    ({"line_items": [{"description": "", "quantity": 1, "unit_price": 1, "amount": 1}]}, "description is required"),
    ({"line_items": [{"description": "a", "quantity": 1, "unit_price": 1, "amount": 1, "x": 1}]}, "unsupported"),
    ({"line_items": [{"description": "a", "quantity": 1, "unit_price": 1, "amount": "NaN"}]}, "finite"),
    ({"status": "DONE"}, "Unsupported"),
    ({"supplier_name": "Valid Ltd", "total": "bad"}, "number"),  # one bad field rejects all
]


@pytest.mark.parametrize(("payload", "message"), BAD_PATCHES)
def test_invalid_corrections_are_rejected_and_nothing_is_stored(client, payload, message) -> None:
    headers = _login(client)
    doc_id = _upload_invoice(client, headers)
    before = client.get(f"/api/documents/{doc_id}", headers=headers).json()

    r = client.patch(f"/api/documents/{doc_id}", headers=headers, json=payload)
    assert r.status_code in (400, 422), r.text
    assert message.lower() in r.json()["detail"].lower()

    after = client.get(f"/api/documents/{doc_id}", headers=headers).json()
    assert after["extracted_fields"] == before["extracted_fields"]
    assert after["corrections"] == []


def test_valid_corrections_are_normalized(client) -> None:
    headers = _login(client)
    doc_id = _upload_invoice(client, headers)
    r = client.patch(
        f"/api/documents/{doc_id}",
        headers=headers,
        json={
            "currency": " usd ",
            "invoice_date": " 2026-01-05 ",
            "supplier_name": "  Northstar\tMedical   Supplies Ltd. ",
            "customer_name": "   ",
            "tax": "33.80",
        },
    )
    assert r.status_code == 200, r.text
    fields = r.json()["extracted_fields"]
    assert fields["currency"] == "USD"
    assert fields["invoice_date"] == "2026-01-05"
    assert fields["supplier_name"] == "Northstar Medical Supplies Ltd."
    assert fields["customer_name"] is None
    assert fields["tax"] == 33.8
    # Only real changes are logged: the date and the cleared customer name.
    assert sorted(c["field"] for c in r.json()["corrections"]) == ["customer_name", "invoice_date"]


def test_correction_to_bad_math_is_flagged(client) -> None:
    headers = _login(client)
    doc_id = _upload_invoice(client, headers)
    r = client.patch(f"/api/documents/{doc_id}", headers=headers, json={"total": 999})
    body = r.json()
    assert body["needs_review"] is True
    assert any(e["field"] == "total" and e["severity"] == "error" for e in body["validation_errors"])


# ---------------------------------------------------------------- uploads & search


def test_upload_filename_cannot_escape_storage(client, tmp_path) -> None:
    headers = _login(client)
    doc_id = _upload_invoice(client, headers, name="..\\..\\..\\evil\x07<script>.csv")
    detail = client.get(f"/api/documents/{doc_id}", headers=headers).json()
    assert "/" not in detail["filename"] and "\\" not in detail["filename"]
    assert "\x07" not in detail["filename"]
    with db_session() as conn:
        path = Path(conn.execute("SELECT file_path FROM documents WHERE id = ?", (doc_id,)).fetchone()[0])
    assert path.resolve().parent == (tmp_path / "uploads").resolve()


def test_search_query_length_is_capped(client) -> None:
    headers = _login(client)
    assert client.get("/api/documents/search", params={"q": "x" * 201}, headers=headers).status_code == 422
    assert client.get("/api/documents/search", params={"q": "x" * 200}, headers=headers).status_code == 200


# ---------------------------------------------------------------- validator rules


def _issues(**fields):
    base = {
        "invoice_number": "INV-1",
        "invoice_date": "2026-01-10",
        "supplier_name": "Acme Ltd",
        "customer_name": "Clinic",
        "subtotal": 100.0,
        "tax": 10.0,
        "total": 110.0,
        "currency": "USD",
        "line_items": [{"description": "Gloves", "quantity": 2, "unit_price": 50.0, "amount": 100.0}],
    }
    base.update(fields)
    return validate_extracted_document(base, raw_text=fields.pop("_raw", "Total 110.00 USD"))


def test_clean_invoice_has_no_issues() -> None:
    assert _issues() == []


def test_line_item_quantity_times_price_must_match_amount() -> None:
    issues = _issues(line_items=[{"description": "Gloves", "quantity": 2, "unit_price": 40.0, "amount": 100.0}])
    assert any(i["field"] == "line_items" and "2 x unit price 40.00 = 80.00" in i["message"] for i in issues)
    # Cent rounding of the unit price is tolerated: 3 x 33.33 printed as 100.00.
    ok = _issues(
        subtotal=100.0,
        line_items=[{"description": "Kit", "quantity": 3, "unit_price": 33.33, "amount": 100.0}],
    )
    assert not any(i["field"] == "line_items" for i in ok)


def test_negative_amounts_are_flagged() -> None:
    issues = _issues(subtotal=-100.0, tax=-10.0, total=-110.0, line_items=[])
    assert any("Negative amount" in i["message"] and i["severity"] == "warning" for i in issues)


def test_invalid_numbers_are_errors_not_silently_passed() -> None:
    issues = _issues(total=math.nan)
    assert any(i["field"] == "total" and "not a valid number" in i["message"] for i in issues)


@pytest.mark.parametrize(
    ("currency", "raw", "expected"),
    [
        ("DOLLARS", "Total 110", "not a 3-letter code"),
        ("EUR", "Total 110.00 USD", "only mentions USD"),
        ("USD", "Paid 10 EUR and 100 USD", "Multiple currencies"),
    ],
)
def test_currency_rules(currency, raw, expected) -> None:
    issues = validate_extracted_document(
        {
            "invoice_number": "INV-1",
            "invoice_date": "2026-01-10",
            "supplier_name": "Acme",
            "subtotal": 100.0,
            "tax": 10.0,
            "total": 110.0,
            "currency": currency,
            "line_items": [],
        },
        raw_text=raw,
    )
    assert any(expected in i["message"] for i in issues)


def test_date_rules() -> None:
    assert any("future" in i["message"] for i in _issues(invoice_date="2999-01-01"))
    assert any("before 2000" in i["message"] for i in _issues(invoice_date="1926-01-01"))
    assert any("Expected YYYY-MM-DD" in i["message"] for i in _issues(invoice_date="2026-13-45"))
