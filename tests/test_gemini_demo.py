"""M5A tests replace the network transport and never contact Gemini."""
import asyncio
import json
import logging
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from candidate_agent import agent
from candidate_agent.app import create_app
from candidate_agent.config import (
    DEMO_INPUT_TOKEN_LIMIT,
    DEMO_OUTPUT_TOKEN_LIMIT,
    DEMO_QUESTION,
    DEMO_RESERVATION_UNITS,
    GEMINI_MODEL,
    ConfigurationError,
    Settings,
)
from candidate_agent.security import ControlError
from candidate_agent.storage import Storage

from test_gemini_transport import envelope
from test_storage import sql, usage

KEY = "synthetic-demo-key"


@pytest.fixture
def options(tmp_path):
    return {
        "environment": "development", "provider": "gemini", "model": GEMINI_MODEL,
        "gemini_free_tier_confirmed": True, "gemini_synthetic_accounting_approved": True,
        "provider_api_key": KEY, "database_path": tmp_path / "demo.db",
        "profile_path": Path("data/candidate.example.yaml"),
        "fixed_cost_microusd": DEMO_RESERVATION_UNITS,
        "max_billable_input_tokens": DEMO_INPUT_TOKEN_LIMIT,
        "max_billable_output_tokens": DEMO_OUTPUT_TOKEN_LIMIT,
    }


@pytest.mark.parametrize(("field", "value"), [
    ("gemini_free_tier_confirmed", False), ("gemini_synthetic_accounting_approved", False),
    ("environment", "test"), ("environment", "production"), ("model", "different"),
    ("paid_calls_enabled", True), ("fixed_cost_microusd", 5_596),
    ("max_billable_input_tokens", None), ("max_billable_output_tokens", 1001),
    ("provider_api_key", " "),
])
def test_demo_settings_fail_closed(options, field, value):
    with pytest.raises(ValidationError):
        Settings(**(options | {field: value}))
    forged = Settings(**options).model_copy(update={field: value})
    with pytest.raises(ControlError, match="service_unavailable"):
        agent.GeminiProvider(settings=forged)


def test_demo_rejects_modified_fixture_and_constructor_bypasses(options, tmp_path):
    original = Settings(**options)
    edited = tmp_path / "candidate.example.yaml"
    edited.write_bytes(original.profile_path.read_bytes() + b"\n")
    with pytest.raises(ControlError, match="service_unavailable"):
        agent.GeminiProvider(settings=Settings(**(options | {"profile_path": edited})))
    with pytest.raises(ControlError, match="service_unavailable"):
        agent.GeminiProvider(httpx.MockTransport(lambda _: pytest.fail("unexpected request")), settings=original)
    live = agent.GeminiProvider(settings=original)
    with pytest.raises(ControlError, match="service_unavailable"):
        asyncio.run(live.generate(agent.build_prompt(live.demo_profile, DEMO_QUESTION)))
    Storage.initialize(original)
    with pytest.raises(ControlError, match="service_unavailable"):
        agent.CandidateAgent(Storage(original), live.demo_profile, agent.FakeProvider())
    with pytest.raises(ConfigurationError):
        with TestClient(create_app(settings=original, provider=agent.FakeProvider())):
            pytest.fail("Gemini must not silently fall back")


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk

    async def aclose(self):
        self.closed = True


def local_client(app):
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 12345))


@pytest.mark.parametrize(("case", "status", "outcome"), [
    ("ok", 200, "success"), ("retry", 503, "provider_error"), ("redirect", 503, "provider_error"),
    ("network", 503, "provider_error"), ("oversize", 502, "invalid_output"),
    ("compressed", 502, "invalid_output"), ("usage", 503, "bound_violation"),
])
def test_demo_https_boundary_and_ledger(options, case, status, outcome, monkeypatch, caplog, capsys):
    config = Settings(**options)
    Storage.initialize(config)
    ledger = Storage(config)
    token = ledger.create_token().token
    headers = {"Authorization": f"Bearer {token}"}
    calls = []
    data = envelope()
    if case == "usage":
        data["usageMetadata"]["totalTokenCount"] = 20_000
    stream = Chunks([b"x" * agent.MAX_PROVIDER_BODY_BYTES, b"x"] if case == "oversize"
                    else [json.dumps(data).encode()])

    class Network(httpx.AsyncBaseTransport):
        def __init__(self, **kwargs):
            assert kwargs == {"verify": True, "trust_env": False, "retries": 0}

        async def handle_async_request(self, request):
            calls.append(request)
            assert usage(ledger) == (1, DEMO_RESERVATION_UNITS)
            assert sql(ledger, "SELECT status FROM question_audit") == [("pending",)]
            if case == "network":
                raise httpx.ConnectError("synthetic-secret-error", request=request)
            if case == "retry":
                return httpx.Response(429, stream=stream)
            if case == "redirect":
                return httpx.Response(307, headers={"Location": "https://example.invalid"}, stream=stream)
            encoding = {"Content-Encoding": "gzip"} if case == "compressed" else {}
            return httpx.Response(200, headers=encoding, stream=stream)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Network)
    monkeypatch.setenv("HTTPS_PROXY", "http://example.invalid")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-ambient-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://example.invalid")
    caplog.set_level(logging.DEBUG)
    app = create_app(settings=config)
    with local_client(app) as client:
        page = client.get("/")
        assert page.status_code == 200 and "Lokalna demonstracja Gemini" in page.text
        assert "syntetycznych jednostek" in page.text and "Google przetwarza dane testowe" in page.text
        assert client.get("/v1/health", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 503
        assert client.get("/v1/health", headers={"Host": "example.invalid"}).status_code == 503
        assert client.post("/v1/chat", json={"message": DEMO_QUESTION}).status_code == 401
        assert client.post("/v1/chat", headers=headers, json={"message": "Dowolne inne pytanie?"}).status_code == 422
        refusal = client.post("/v1/chat", headers=headers, json={"message": "Jaki jest prywatny adres kandydata?"})
        assert refusal.json()["status"] == "privacy_restricted"
        assert not calls and usage(ledger) == (0, 0)
        reply = client.post("/v1/chat", headers=headers, json={"message": DEMO_QUESTION})
        assert reply.status_code == status
        if case == "usage":
            assert client.post("/v1/chat", headers=headers, json={"message": DEMO_QUESTION}).status_code == 503
            assert sql(ledger, "SELECT stopped FROM budget") == [(1,)]
    assert usage(ledger) == (1, DEMO_RESERVATION_UNITS)
    assert sql(ledger, "SELECT outcome FROM attempts") == [(outcome,)]
    assert len(calls) == 1
    assert stream.closed or case == "network"
    [request] = calls
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
    )
    assert request.method == "POST" and request.headers["x-goog-api-key"] == KEY
    assert request.headers["accept-encoding"] == "identity" and "authorization" not in request.headers
    wire = json.loads(request.content)
    assert wire["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "MINIMAL", "includeThoughts": False}
    assert int(request.headers["content-length"]) == len(request.content) <= agent.MAX_REQUEST_BYTES
    assert json.loads(wire["contents"][0]["parts"][1]["text"]) == {"pytanie": DEMO_QUESTION}
    logged = capsys.readouterr().out + caplog.text
    for private in (KEY, token, "synthetic-ambient-key", "synthetic-secret-error"):
        assert private not in page.text + reply.text + logged
    assert DEMO_QUESTION not in logged
