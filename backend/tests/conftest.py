from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_real_llm_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """backend/.env may hold a real OPENAI_API_KEY; tests must never call the paid API.

    Tests that exercise the LLM path set a fake key and mock httpx explicitly.
    """
    monkeypatch.setenv("OPENAI_API_KEY", "")


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Login/signup limits are process-wide; each test starts with clean counters."""
    from app import ratelimit

    for limiter in (ratelimit.login_failures, ratelimit.login_failures_by_ip, ratelimit.signups):
        limiter.reset()
    yield
