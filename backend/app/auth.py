from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import get_settings
from .db import db_session
from .ratelimit import login_failures, login_failures_by_ip, signups
from .schemas import AuthResponse, LoginRequest, SignupRequest, UserResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])
security = HTTPBearer(auto_error=False)

PBKDF2_ITERATIONS = 200_000

# Checked when the email is unknown, so a wrong email takes as long as a wrong password and
# response times do not reveal which emails have accounts.
_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("not-a-real-password")
    return _DUMMY_HASH


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _too_many(retry_after: int, what: str) -> HTTPException:
    minutes = max(1, round(retry_after / 60))
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many {what}. Try again in about {minutes} minute(s).",
        headers={"Retry-After": str(retry_after)},
    )


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, hash_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except ValueError:
        return False

    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return hmac.compare_digest(actual, expected)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_access_token(user_id: str, email: str) -> str:
    settings = get_settings()
    payload = {
        "sub": user_id,
        "email": email,
        "exp": int(time.time()) + settings.token_ttl_seconds,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(
        settings.auth_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict | None:
    try:
        payload_b64, sig_b64 = token.split(".", 1)
    except ValueError:
        return None

    settings = get_settings()
    expected_sig = hmac.new(
        settings.auth_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()

    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception:
        return None

    if not hmac.compare_digest(expected_sig, provided_sig):
        return None

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None

    if not isinstance(payload, dict) or payload.get("exp", 0) < int(time.time()):
        return None
    return payload


def seed_demo_user() -> None:
    demo_email = "demo@docintelligence.com"
    now = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?", (demo_email,)
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO users (id, name, email, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "user-demo-1",
                    "Demo Reviewer",
                    demo_email,
                    hash_password("demo12345"),
                    now,
                ),
            )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> UserResponse:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication token.",
        )

    payload = decode_access_token(credentials.credentials)
    if payload is None or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )

    with db_session() as conn:
        row = conn.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (payload["sub"],),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found for authentication token.",
        )

    return UserResponse(id=row["id"], name=row["name"], email=row["email"])


@router.post("/signup", response_model=AuthResponse, status_code=201)
def signup(body: SignupRequest, request: Request) -> AuthResponse:
    ip = _client_ip(request)
    wait = signups.retry_after(ip)
    if wait:
        raise _too_many(wait, "sign-up attempts")
    signups.record(ip)

    now = datetime.now(timezone.utc).isoformat()
    user_id = f"user-{uuid.uuid4().hex[:12]}"
    password_hash = hash_password(body.password)

    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?", (body.email,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        conn.execute(
            """
            INSERT INTO users (id, name, email, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, body.name, body.email, password_hash, now),
        )

    token = create_access_token(user_id, body.email)
    return AuthResponse(
        token=token,
        user=UserResponse(id=user_id, name=body.name, email=body.email),
    )


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request) -> AuthResponse:
    ip = _client_ip(request)
    account_key = f"{ip}|{body.email}"
    wait = max(login_failures.retry_after(account_key), login_failures_by_ip.retry_after(ip))
    if wait:
        raise _too_many(wait, "failed login attempts")

    with db_session() as conn:
        row = conn.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (body.email,),
        ).fetchone()

    stored_hash = row["password_hash"] if row is not None else _dummy_hash()
    password_ok = verify_password(body.password, stored_hash)
    if row is None or not password_ok:
        login_failures.record(account_key)
        login_failures_by_ip.record(ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    login_failures.reset(account_key)

    token = create_access_token(row["id"], row["email"])
    return AuthResponse(
        token=token,
        user=UserResponse(id=row["id"], name=row["name"], email=row["email"]),
    )
