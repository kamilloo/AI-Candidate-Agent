"""Exercise google-genai's actual async HTTP path through MockTransport."""
import asyncio
import json
import logging
from dataclasses import replace
from importlib.metadata import version

import httpx
import pytest

from candidate_agent import agent
from candidate_agent.agent import CandidateAgent, GeminiProvider, UNKNOWN, build_prompt, load_profile
from candidate_agent.config import Settings
from candidate_agent.security import ControlError

from test_candidate_execution import UNKNOWN_JSON, ask
from test_storage import make_ledger, sql, usage


def envelope(*, text=UNKNOWN_JSON, reason="STOP", parts=None):
    return {
        "candidates": [{
            "finishReason": reason,
            "content": {"role": "model", "parts": [{"text": text}] if parts is None else parts},
        }],
        "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 4,
                          "thoughtsTokenCount": 5, "totalTokenCount": 20},
    }


@pytest.mark.parametrize(("scenario", "error"), [
    ("success", None), (400, "service_unavailable"), (429, "service_unavailable"),
    (503, "service_unavailable"), (307, "service_unavailable"),
    ("connect_failure", "service_unavailable"), ("read_timeout", "request_timeout"),
])
def test_sdk_sends_one_nonstreaming_developer_api_http_request(
    tmp_path, scenario, error, monkeypatch, capsys, caplog,
):
    storage, _ = make_ledger(tmp_path)
    profile = load_profile(Settings().profile_path)
    token = storage.create_token().token
    requests = []
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-ambient-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://example.invalid/")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")

    async def transport(request):
        requests.append(request)
        assert usage(storage) == (1, 50_000)
        if scenario == "connect_failure":
            raise httpx.ConnectError("sensitive network error", request=request)
        if scenario == "read_timeout":
            raise httpx.ReadTimeout("sensitive network error", request=request)
        if scenario == 307:
            return httpx.Response(307, headers={"Location": "https://example.invalid/"},
                                  json={"error": {"message": "sensitive network error"}})
        if isinstance(scenario, int):
            return httpx.Response(scenario, json={"error": {"message": "sensitive network error"}})
        return httpx.Response(200, json=envelope(parts=[
            {"text": UNKNOWN_JSON, "thoughtSignature": "c3ludGhldGlj", "thought": False},
        ]))

    service = CandidateAgent(storage, profile, GeminiProvider(httpx.MockTransport(transport)))
    if error is None:
        assert ask(service, token)[0].answer == UNKNOWN
    else:
        with pytest.raises(ControlError, match=f"^{error}$"):
            ask(service, token)
    assert version("google-genai") == "3.7.0"
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
    )
    assert request.headers["x-goog-api-key"] == "offline-test-key"
    assert token not in str(request.headers)
    assert "authorization" not in request.headers
    limits = request.extensions["timeout"]
    assert 0 < limits["read"] <= 58
    assert set(limits.values()) == {limits["read"]}
    assert len(request.content) <= agent.MAX_REQUEST_BYTES
    wire = json.loads(request.content)
    assert set(wire) == {"contents", "systemInstruction", "generationConfig", "serviceTier"}
    assert wire["serviceTier"] == "standard"
    assert wire["systemInstruction"]["parts"] == [{"text": agent.SYSTEM_INSTRUCTION}]
    [content] = wire["contents"]
    assert content["role"] == "user"
    evidence, question = [json.loads(part["text"]) for part in content["parts"]]
    assert question == {"pytanie": "Czy kandydat zna Pythona?"}
    assert [record["id"] for record in evidence["rekordy_cv"]] == ["SUM-001", "TEC-001"]
    config = wire["generationConfig"]
    assert config == {
        "candidateCount": 1, "maxOutputTokens": 1000, "responseMimeType": "application/json",
        "responseJsonSchema": agent._RESPONSE_SCHEMA,
        # Observed SDK 3.7.0 bytes. The REST reference uses camelCase for
        # these two nested fields, and live compatibility remains a gate.
        "thinkingConfig": {"thinking_level": "MINIMAL", "include_thoughts": False},
    }
    schema = config["responseJsonSchema"]
    assert schema["required"] == ["status", "claims"] and not schema["additionalProperties"]
    assert schema["properties"]["status"]["enum"] == [
        "answered", "partially_answered", "unknown", "out_of_scope",
    ]
    assert schema["properties"]["claims"]["maxItems"] == 3
    assert schema["properties"]["claims"]["items"] == {"$ref": "#/$defs/ModelClaim"}
    claim_schema = schema["$defs"]["ModelClaim"]
    assert not claim_schema["additionalProperties"]
    assert claim_schema["required"] == ["text", "evidence_id", "quote"]
    assert {key: (value["minLength"], value["maxLength"])
            for key, value in claim_schema["properties"].items()} == {
        "text": (1, 240), "evidence_id": (1, 32), "quote": (1, 200),
    }
    assert sql(storage, "SELECT known_estimate_microusd FROM attempts") == [(17 if error is None else None,)]
    logs = capsys.readouterr().out + caplog.text
    for private in (token, "offline-test-key", "sensitive network error", UNKNOWN_JSON,
                    question["pytanie"], "c3ludGhldGlj", agent.SYSTEM_INSTRUCTION):
        assert private not in logs


@pytest.mark.parametrize("response", [
    envelope(reason="MAX_TOKENS"), envelope(reason="SAFETY"), envelope(text=UNKNOWN_JSON[:-1]),
    envelope(parts=[{"functionCall": {"name": "unavailable_tool"}}]),
    envelope(parts=[{"text": UNKNOWN_JSON, "functionCall": {"name": "unavailable_tool"}}]),
    envelope(parts=[{"text": UNKNOWN_JSON}, {"text": "additional part"}]),
    envelope(parts=[{"text": UNKNOWN_JSON, "thought": True}]),
    envelope(parts=[{"text": UNKNOWN_JSON, "thoughtSignature": 123}]),
    {**envelope(), "candidates": envelope()["candidates"] * 2},
    {**envelope(), "candidates": []}, {**envelope(), "promptFeedback": {"blockReason": "SAFETY"}},
    '{"candidates":[],"candidates":[]}', "not JSON", " " * (64 * 1024 + 1),
])
def test_invalid_sdk_envelopes_never_continue_or_return_success(tmp_path, response):
    storage, _ = make_ledger(tmp_path)
    profile = load_profile(Settings().profile_path)
    calls = 0

    def transport(request):
        nonlocal calls
        calls += 1
        if isinstance(response, str):
            return httpx.Response(200, text=response)
        return httpx.Response(200, json=response)

    combined = CandidateAgent(storage, profile, GeminiProvider(httpx.MockTransport(transport)))
    with pytest.raises(ControlError, match="invalid_provider_response"):
        ask(combined, storage.create_token().token)
    assert calls == 1
    assert sql(storage, "SELECT outcome FROM attempts") == [("invalid_output",)]
    assert sql(storage, "SELECT answer FROM question_audit") == [(None,)]
    assert usage(storage) == (1, 50_000)


def test_sdk_adapter_refuses_live_transport_and_an_expired_deadline():
    with pytest.raises(ControlError, match="service_unavailable"):
        GeminiProvider(httpx.AsyncHTTPTransport())

    def unexpected_http(request):
        pytest.fail("Expired request reached the transport")

    mock = GeminiProvider(httpx.MockTransport(unexpected_http))
    prompt = build_prompt(load_profile(Settings().profile_path), "Pytanie testowe")
    with pytest.raises(ControlError, match="request_timeout"):
        asyncio.run(mock.generate(replace(prompt, deadline=0)))
