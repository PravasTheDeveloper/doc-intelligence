from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .auth import router as auth_router
from .auth import seed_demo_user
from .config import get_settings
from .db import init_db
from .documents import router as documents_router

MIN_SECRET_LENGTH = 32

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_demo_user()
    if len(get_settings().auth_secret) < MIN_SECRET_LENGTH:
        logging.getLogger("doc_intelligence").warning(
            "DOC_INTEL_AUTH_SECRET is shorter than %d characters and could be guessed. Leave it "
            "empty to auto-generate one, or set a long random value in backend/.env.",
            MIN_SECRET_LENGTH,
        )
    yield


app = FastAPI(
    title="Doc Intelligence API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.path.startswith("/api/"):
        # Invoice data and tokens must not be kept in shared or browser caches.
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(auth_router)
app.include_router(documents_router)
