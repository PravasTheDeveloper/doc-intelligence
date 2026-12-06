from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app import extractor
from app.extractor import build_llm_request, extract_invoice_fields

SAMPLE_TEXT = "Care Supply Partners\nInvoice No: INV-9001\nTotal: 220.00 USD"


def _fake_response(status: int, body: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        status, json=body, request=httpx.Request("POST", "https://api.test/v1/chat/completions")
    )


def _chat_reply(content: dict[str, Any]) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": json.dumps(content)}}]}


@pytest.fixture()
def llm_env(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.test/v1")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5.4-nano")
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", "none")
    return []


def test_gpt5_request_uses_reasoning_effort_and_strict_schema_not_temperature() -> None:
    body = build_llm_request("text", "gpt-5.4-nano", "low")
    assert body["model"] == "gpt-5.4-nano"
    assert body["reasoning_effort"] == "low"
    assert "temperature" not in body
    assert "max_completion_tokens" not in body and "max_tokens" not in body
    fmt = body["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    schema = fmt["json_schema"]["schema"]
    # Strict mode: every property must be required and no extras allowed.
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["additionalProperties"] is False

    legacy = build_llm_request("text", "gpt-4o-mini", "none")
    assert legacy["temperature"] == 0 and "reasoning_effort" not in legacy


def test_llm_output_is_sanitized(llm_env: list, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        captured["url"] = url
        captured["json"] = kwargs["json"]
        return _fake_response(
            200,
            _chat_reply(
                {
                    "invoice_number": " INV-9001 ",
                    "invoice_date": "25/11/2026",
                    "supplier_name": "Care Supply Partners",
                    "customer_name": None,
                    "subtotal": "200.00",
                    "tax": 20,
                    "total": "$220.00",
                    "currency": "usd",
                    "line_items": [
                        {"description": "Gloves", "quantity": 2, "unit_price": 100, "amount": 200},
                        {"description": "", "quantity": 1, "unit_price": 1, "amount": 1},
                        "not-an-object",
                    ],
                    "confidence": {"invoice_number": 1.7, "customer_name": 0.9, "total": "x"},
                }
            ),
        )

    monkeypatch.setattr(extractor.httpx, "post", fake_post)
    result = extract_invoice_fields(SAMPLE_TEXT)

    assert captured["url"] == "https://api.test/v1/chat/completions"
    assert captured["json"]["model"] == "gpt-5.4-nano"
    assert result["extraction_mode"] == "llm"
    assert result["invoice_number"] == "INV-9001"
    assert result["invoice_date"] == "2026-11-25"
    assert (result["subtotal"], result["tax"], result["total"]) == (200.0, 20.0, 220.0)
    assert result["currency"] == "USD"
    assert result["line_items"] == [
        {"description": "Gloves", "quantity": 2.0, "unit_price": 100.0, "amount": 200.0}
    ]
    conf = result["confidence"]
    assert conf["invoice_number"] == 1.0  # clamped
    assert conf["customer_name"] == 0.0  # value is null, so no confidence
    assert conf["total"] == 0.5  # unparseable score -> neutral default


@pytest.mark.parametrize(
    "response",
    [
        _fake_response(400, {"error": {"message": "The model `gpt-5.4-nano` does not exist"}}),
        _fake_response(200, {"choices": [{"message": {"content": "not json"}}]}),
        _fake_response(200, {"choices": [{"message": {"content": None, "refusal": "no"}}]}),
    ],
)
def test_llm_failures_fall_back_to_local_rules(
    llm_env: list, monkeypatch: pytest.MonkeyPatch, response: httpx.Response
) -> None:
    monkeypatch.setattr(extractor.httpx, "post", lambda url, **kw: response)
    result = extract_invoice_fields(SAMPLE_TEXT)
    assert result["extraction_mode"] == "local_fallback"
    assert result["invoice_number"] == "INV-9001"


def test_network_error_falls_back(llm_env: list, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(extractor.httpx, "post", boom)
    assert extract_invoice_fields(SAMPLE_TEXT)["extraction_mode"] == "local_fallback"
