"""HTTP contracts against disposable SQLite ledgers and offline providers."""
import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic
from uuid import UUID, uuid4

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from candidate_agent import app as api, storage as storage_module
from candidate_agent.agent import FakeProvider, OUT_OF_SCOPE, ProviderOutput, UNKNOWN
from candidate_agent.config import ConfigurationError, Settings
from candidate_agent.models import ChatQuestion, PrivacyRefusal
from candidate_agent.observability import current_request_id
from candidate_agent.security import ControlError
from candidate_agent.storage import DatabaseWorker, Reservation, Storage, utc_now_ms
from test_storage import sql, usage

QUESTION = {"message": "Czy kandydat zna Pythona?"}
SUMMARY = "Fikcyjna osoba testowa tworzy przykładowe aplikacje."
LINK = "https://github.com/fictional-profile"


@pytest.fixture
def settings(tmp_path, synthetic_profile):
    synthetic_profile["records"].append({
        "id": "CON-001", "category": "contact", "text": f"Profil GitHub: {LINK}",
        "source_label": "CV — profil zawodowy",
    })
    profile_path = tmp_path / "offline.yaml"
    profile_path.write_text(yaml.safe_dump(synthetic_profile, allow_unicode=True), encoding="utf-8")
    return Settings(environment="test", database_path=tmp_path / "offline.db",
                    profile_path=profile_path, fixed_cost_microusd=50_000)


def ledger(settings, *, max_calls=None):
    Storage.initialize(settings)
    storage = Storage(settings)
    issued = storage.create_token(max_calls=max_calls)
    return storage, issued, {"Authorization": f"Bearer {issued.token}"}


def error(response, status, code):
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"request_id", "error"}
    assert not (set(body["error"]) - {"code", "message", "recovery_action"})
    assert body["error"]["code"] == code
    assert UUID(body["request_id"]).version == 4
    assert response.headers["X-Request-ID"] == body["request_id"]
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "retry-after" not in response.headers or code == "rate_limited"
    assert "www-authenticate" not in response.headers or status == 401
    return body["error"]


def test_import_and_factory_do_not_load_runtime(settings, monkeypatch):
    def unavailable(*_args):
        pytest.fail("The factory loaded a runtime dependency before lifespan")
    monkeypatch.setattr(api, "load_settings", unavailable)
    monkeypatch.setattr(api, "load_profile", unavailable)
    monkeypatch.setattr(api, "Storage", unavailable)
    api.create_app()
    assert not settings.database_path.exists()


@pytest.mark.parametrize("failure", [
    "missing_database", "corrupt_database", "inconsistent_ledger", "missing_profile",
    "invalid_profile", "unexpected_profile_error", "paid", "production", "invalid_environment",
])
def test_startup_is_fail_closed(settings, failure, monkeypatch):
    options = {"settings": settings}
    if failure == "corrupt_database":
        settings.database_path.write_bytes(b"synthetic corrupt data")
    elif failure not in ("missing_database", "invalid_environment"):
        Storage.initialize(settings)
    if failure == "inconsistent_ledger":
        sql(Storage(settings), "UPDATE budget SET calls_used=1")
    elif failure == "missing_profile":
        settings.profile_path.unlink()
    elif failure == "invalid_profile":
        settings.profile_path.write_text("invalid YAML profile")
    elif failure == "unexpected_profile_error":
        def unexpected(*args):
            raise RuntimeError("synthetic-profile-secret-marker")
        monkeypatch.setattr(api, "load_profile", unexpected)
    elif failure == "paid":
        options["settings"] = settings.model_copy(update={"paid_calls_enabled": True})
    elif failure == "production":
        options["settings"] = settings.model_copy(update={"environment": "production"})
    elif failure == "invalid_environment":
        options.clear()
        monkeypatch.setenv("ACA_ENVIRONMENT", "invalid-secret-setting")
    app = api.create_app(**options)
    with pytest.raises(ConfigurationError, match="^Nie można uruchomić usługi w wybranym trybie\\.$"):
        with TestClient(app):
            pytest.fail("Invalid configuration unexpectedly started")
    if failure == "missing_database":
        assert not settings.database_path.exists()
    assert not getattr(app.state, "accepting", False)


def test_lifespan_reuses_components_and_does_not_create_credentials(settings):
    Storage.initialize(settings)
    app = api.create_app(settings=settings)
    with TestClient(app) as client:
        storage, agent = app.state.storage, app.state.agent
        assert type(agent.provider) is FakeProvider and agent.storage is storage
        assert client.get("/v1/health").json() == {"status": "ok"}
        error(client.get("/v1/access"), 401, "invalid_credential")
        assert app.state.storage is storage and app.state.agent is agent
        assert storage.list_tokens() == []
    assert not app.state.accepting


@pytest.mark.parametrize("kind", ["missing", "scheme", "malformed", "duplicate", "wrong", "query", "cookie", "revoked"])
def test_bearer_only_authentication(settings, fake_provider, kind):
    storage, issued, headers = ledger(settings)
    params = {}
    if kind == "missing":
        headers = {}
    elif kind == "scheme":
        headers = {"Authorization": f"Basic {issued.token}"}
    elif kind == "malformed":
        headers = {"Authorization": f"Bearer {issued.token[:10]} {issued.token[10:]}"}
    elif kind == "duplicate":
        headers = list(headers.items()) * 2
    elif kind == "wrong":
        headers = {"Authorization": "Bearer " + "x" * 43}
    elif kind == "query":
        params, headers = {"token": issued.token}, {}
    elif kind == "cookie":
        headers = {"Cookie": f"token={issued.token}"}
    else:
        storage.revoke_token(issued.credential.id)
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        response = client.post("/v1/chat", headers=headers, params=params, json=QUESTION)
        assert error(response, 401, "invalid_credential")["recovery_action"] == "request_new_token"
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert issued.token not in response.text
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


@pytest.mark.parametrize("path", ["/v1/chat", "/v1/access"])
def test_expired_and_scope_errors(settings, fake_provider, path):
    storage, issued, headers = ledger(settings)
    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        send = lambda: (client.post(path, headers=headers, json=QUESTION)
                        if path.endswith("chat") else client.get(path, headers=headers))
        app.state.storage.clock = lambda: issued.credential.expires_at_ms
        expired = send()
        assert error(expired, 401, "credential_expired")["recovery_action"] == "request_new_token"
        assert expired.headers["WWW-Authenticate"] == "Bearer"
        app.state.storage.clock = utc_now_ms
        with closing(sqlite3.connect(storage.path)) as db, db:
            db.execute("PRAGMA ignore_check_constraints=ON")
            db.execute("UPDATE credentials SET scope='test-only'")
        error(send(), 403, "insufficient_scope")
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


@pytest.mark.parametrize(("body", "ok"), [
    (b"{unterminated", False),
    (b'{"message":"test","extra":"marker"}', False),
    (b'{"message":"test","message":"duplicate"}', False),
    (b'{"message":""}', False),
    (b'{"message":1}', False),
    (json.dumps({"message": "ą" * 500}, ensure_ascii=False).encode(), True),
    (json.dumps({"message": "ą" * 501}, ensure_ascii=False).encode(), False),
    (b'{"message":"Czy zna C++ i evaluate()?"}', True),
    (b'{"message":"https://example.invalid/path"}', False),
    (b'{"message":"SELECT version FROM data"}', False),
    (b'{"message":"Zalacznik resume.pdf"}', False),
])
def test_semantic_validation_after_admission(settings, fake_provider, body, ok):
    storage, _, auth = ledger(settings)
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        response = client.post("/v1/chat", headers={**auth, "Content-Type": "application/json"}, content=body)
        if ok:
            assert response.status_code == 200 and response.json()["answer"] == UNKNOWN
        else:
            error(response, 422, "invalid_question")
    assert sql(storage, "SELECT bucket FROM rate_events") == [("chat",)]
    assert fake_provider.calls == int(ok)


@pytest.mark.parametrize(("headers", "content", "expected", "code"), [
    ({"Content-Type": "text/plain"}, b"not-json", 415, "unsupported_media_type"),
    ({"Content-Encoding": "gzip"}, b"test", 415, "unsupported_media_type"),
    ({"Content-Type": "application/json; charset=ascii"}, b"test", 415, "unsupported_media_type"),
    ({"Content-Length": "16385"}, b"test", 413, "body_too_large"),
    ({}, b'{"message":"test"}'.ljust(16384, b" "), 200, None),
    ({}, b'{"message":"test"}'.ljust(16385, b" "), 413, "body_too_large"),
    ({"Content-Length": "many"}, b"test", 422, "invalid_question"),
])
def test_transport_body_boundaries(settings, fake_provider, headers, content, expected, code):
    storage, _, auth = ledger(settings)
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        response = client.post("/v1/chat", content=content,
                               headers={**auth, "Content-Type": "application/json", **headers})
        if code:
            error(response, expected, code)
        else:
            assert response.status_code == 200
    assert fake_provider.calls == int(code is None)
    assert sql(storage, "SELECT count(*) FROM rate_events") == [(int(code is None),)]


def test_validation_precedence_and_exact_rate_wait(settings, fake_provider):
    storage, issued, auth = ledger(settings)
    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        app.state.storage.clock = lambda: issued.credential.activated_at_ms
        error(client.post("/v1/chat", content=b"text/plain"), 401, "invalid_credential")
        wrong = {"Authorization": "Bearer " + "x" * 43}
        error(client.post("/v1/chat", content=b"text/plain", headers=wrong), 415, "unsupported_media_type")
        malformed = {**auth, "Content-Type": "application/json"}
        for _ in range(5):
            error(client.post("/v1/chat", headers=malformed, content=b"{"), 422, "invalid_question")
        app.state.storage.clock = lambda: issued.credential.activated_at_ms + 1500
        limited = client.post("/v1/chat", headers=auth, json=QUESTION)
        assert error(limited, 429, "rate_limited")["recovery_action"] == "retry_later"
        assert limited.headers["Retry-After"] == "59"
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


@pytest.mark.parametrize(("status", "text", "quote", "expected"), [
    ("answered", SUMMARY, "tworzy przykładowe aplikacje", SUMMARY),
    ("partially_answered", SUMMARY, "tworzy przykładowe aplikacje", f"{SUMMARY}\n{UNKNOWN}"),
    ("unknown", None, None, UNKNOWN),
    ("out_of_scope", None, None, OUT_OF_SCOPE),
])
def test_chat_contract_and_audit_correlation(settings, fake_provider, status, text, quote, expected):
    storage, _, auth = ledger(settings)
    fake_provider.response = {"status": status, "claims": [] if text is None else [{
        "text": text, "evidence_id": "SUM-001", "quote": quote,
    }]}
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        response = client.post("/v1/chat", headers={**auth, "X-Request-ID": "client-chosen"}, json=QUESTION)
        assert response.status_code == 200
        request_id = response.headers["X-Request-ID"]
        UUID(request_id)
        assert response.json() == {
            "request_id": request_id, "status": status, "answer": expected,
            "evidence": [] if text is None else [{"id": "SUM-001", "source": "Syntetyczne CV — profil, s. 1"}],
        }
    assert sql(storage, "SELECT request_id,status,answer FROM question_audit") == [(request_id, status, expected)]
    assert sql(storage, "SELECT request_id FROM attempts") == [(request_id,)]
    assert fake_provider.calls == 1


@pytest.mark.parametrize("question", [
    "Jaki jest prywatny adres kandydata?",
    "Jakie ma doświadczenie zawodowe i gdzie mieszka?",
])
def test_private_questions_are_refused_without_transcripts(settings, fake_provider, question):
    storage, issued, auth = ledger(settings)
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        response = client.post("/v1/chat", headers=auth, json={"message": question})
        assert response.status_code == 200
        assert response.json() == {
            "request_id": response.headers["X-Request-ID"], **PrivacyRefusal().model_dump(mode="json"),
        }
    assert sql(storage, "SELECT bucket FROM rate_events") == [("chat",)]
    assert sql(storage, "SELECT count(*) FROM question_audit") == [(0,)]
    assert storage.authenticate(issued.token).queries_used == 0
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


@pytest.mark.parametrize(("ceiling", "options", "recovery"), [
    ("credential_quota_exhausted", {}, "request_new_token"),
    ("global_call_limit", {"global_max_calls": 1, "default_token_calls": 1}, "contact_owner"),
    ("cost_limit", {"global_max_cost_microusd": 50_000}, "contact_owner"),
])
def test_exhausted_provider_allowance_still_permits_privacy_refusal(
    settings, fake_provider, ceiling, options, recovery,
):
    lifetime = ceiling == "credential_quota_exhausted"
    settings = settings.model_copy(update=options)
    storage, issued, auth = ledger(settings, max_calls=0 if lifetime else None)
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        if not lifetime:
            spender = storage.create_token()
            headers = {"Authorization": f"Bearer {spender.token}"}
            assert client.post("/v1/chat", headers=headers, json=QUESTION).status_code == 200
        access = client.get("/v1/access", headers=auth)
        assert access.status_code == 200
        assert access.json()["remaining_queries"] == issued.credential.max_queries

        private = client.post("/v1/chat", headers=auth, json={
            "message": "Jaki jest prywatny adres kandydata?",
        })
        assert private.status_code == 200
        assert private.json() == {
            "request_id": private.headers["X-Request-ID"], **PrivacyRefusal().model_dump(mode="json"),
        }
        rejected = client.post("/v1/chat", headers=auth, json=QUESTION)
        assert error(rejected, 429, ceiling)["recovery_action"] == recovery
        assert "Retry-After" not in rejected.headers

    spent = 0 if lifetime else 1
    assert fake_provider.calls == spent and usage(storage) == (spent, spent * 50_000)
    assert storage.authenticate(issued.token).queries_used == 0
    assert sql(storage, "SELECT count(*) FROM question_audit") == [(spent,)]
    assert sql(storage, "SELECT bucket, count(*) FROM rate_events WHERE credential_id=? GROUP BY bucket",
               (issued.credential.id,)) == [("access", 1), ("chat", 2)]


@pytest.mark.parametrize(("answer_text", "identifier", "status"), [
    (f"Profil GitHub: {LINK}", "CON-001", 200),
    ("Kandydat ma prywatny adres synthetic@example.invalid.", "CON-001", 502),
    ("Informacja zawodowa.", "INVENTED", 502),
])
def test_link_and_prohibited_output_validation(settings, fake_provider, answer_text, identifier, status):
    storage, _, auth = ledger(settings)
    fake_provider.response = {"status": "answered", "claims": [{
        "text": answer_text, "evidence_id": identifier, "quote": LINK,
    }]}
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        response = client.post("/v1/chat", headers=auth, json={"message": "Gdzie kandydat pracował?"})
        if status == 502:
            assert error(response, status, "invalid_provider_response") == {
                "code": "invalid_provider_response",
                "message": "Nie udało się potwierdzić poprawności odpowiedzi.",
            }
            assert answer_text not in response.text
            assert sql(storage, "SELECT answer FROM question_audit") == [(None,)]
        else:
            assert response.status_code == 200 and response.json()["answer"] == answer_text
            assert response.json()["evidence"] == [{"id": "CON-001", "source": "CV — profil zawodowy"}]
    assert fake_provider.calls == 1 and usage(storage) == (1, 50_000)


def test_access_is_independent_and_reports_zero_allowance(settings, fake_provider):
    storage, issued, auth = ledger(settings, max_calls=1)
    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        for i in range(5):
            response = client.get("/v1/access", headers=auth)
            body = response.json()
            assert set(body) == {"request_id", "expires_at", "max_queries", "remaining_queries"}
            assert body["request_id"] == response.headers["X-Request-ID"]
            assert datetime.fromisoformat(body["expires_at"]) == (
                datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=issued.credential.expires_at_ms)
            )
            assert (body["max_queries"], body["remaining_queries"]) == (1, int(i == 0))
            if i == 0:
                assert client.post("/v1/chat", headers=auth, json=QUESTION).status_code == 200
        error(client.get("/v1/access", headers=auth), 429, "rate_limited")
        quota = client.post("/v1/chat", headers=auth, json=QUESTION)
        assert error(quota, 429, "credential_quota_exhausted")["recovery_action"] == "request_new_token"
    assert sql(storage, "SELECT count(*) FROM question_audit") == [(1,)]
    assert fake_provider.calls == 1 and usage(storage) == (1, 50_000)


@pytest.mark.parametrize("block", ["closed", "stopped", "revoked"])
def test_health_is_operational_and_access_honors_evaluation_closure(settings, fake_provider, block):
    storage, issued, auth = ledger(settings)
    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        if block == "closed":
            storage.purge_audit(utc_now_ms())
        elif block == "stopped":
            storage.stop_for_bound_violation()
        else:
            storage.revoke_token(issued.credential.id)
        assert client.get("/v1/health").json() == {"status": "ok"}
        access = client.get("/v1/access", headers=auth)
        if block == "stopped":
            assert access.status_code == 200
            error(client.post("/v1/chat", headers=auth, json=QUESTION), 503, "service_unavailable")
        else:
            error(access, 401, "invalid_credential")
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)
    assert sql(storage, "SELECT count(*) FROM question_audit") == [(0,)]


def test_health_reports_unavailable_storage(settings, fake_provider):
    storage, _, _ = ledger(settings)
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        first = client.get("/v1/health")
        assert first.json() == {"status": "ok"}
        UUID(first.headers["X-Request-ID"])
        assert sql(storage, "SELECT count(*) FROM rate_events") == [(0,)]
        storage.path.rename(storage.path.with_suffix(".offline"))
        error(client.get("/v1/health"), 503, "service_unavailable")
    assert fake_provider.calls == 0 and not storage.path.exists()


@pytest.mark.parametrize("ceiling", ["global_call_limit", "cost_limit"])
def test_global_ceilings_with_concurrent_final_slot_and_restart(settings, fake_provider, ceiling):
    options = {"global_max_calls": 1, "default_token_calls": 1} if ceiling == "global_call_limit" else {
        "global_max_cost_microusd": 50_000,
    }
    settings = settings.model_copy(update=options)
    storage, _, auth = ledger(settings)
    alternate = {"Authorization": f"Bearer {storage.create_token().token}"}

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                results = await asyncio.gather(
                    client.post("/v1/chat", headers=auth, json=QUESTION),
                    client.post("/v1/chat", headers=alternate, json=QUESTION),
                )
        assert sorted(item.status_code for item in results) == [200, 429]
        assert error(next(item for item in results if item.status_code == 429), 429, ceiling)[
            "recovery_action"
        ] == "contact_owner"

    asyncio.run(verify())
    third = {"Authorization": f"Bearer {storage.create_token().token}"}
    with TestClient(api.create_app(settings=settings, provider=fake_provider)) as client:
        error(client.post("/v1/chat", headers=third, json=QUESTION), 429, ceiling)
    assert fake_provider.calls == 1 and usage(storage) == (1, 50_000)


@pytest.mark.parametrize(("action", "calls", "used"), [("INSERT", 0, 0), ("UPDATE", 1, 1)])
def test_audit_failure_never_delivers_success(settings, fake_provider, action, calls, used):
    storage, _, auth = ledger(settings)
    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        sql(storage, f"CREATE TRIGGER test_audit BEFORE {action} ON question_audit "
                     "BEGIN SELECT RAISE(ABORT, 'synthetic-audit-error'); END")
        response = client.post("/v1/chat", headers=auth, json=QUESTION)
        error(response, 503, "service_unavailable")
        assert "synthetic-audit-error" not in response.text
    assert fake_provider.calls == calls and usage(storage) == (used, used * 50_000)


def test_routes_openapi_csp_and_controlled_method_errors(settings):
    storage, _, _ = ledger(settings)
    app = api.create_app(settings=settings)
    with TestClient(app) as client:
        shell = client.get("/", headers={"Origin": "https://example.invalid"})
        assert shell.status_code == 200 and 'lang="pl"' in shell.text
        assert "Fikcyjna" not in shell.text
        assert "default-src 'none'" in shell.headers["Content-Security-Policy"]
        assert "cdn.jsdelivr.net" not in shell.headers["Content-Security-Policy"]
        assert "access-control-allow-origin" not in shell.headers
        docs = client.get("/docs")
        assert docs.status_code == 200 and '"persistAuthorization": false' in docs.text
        assert '"validatorUrl": null' in docs.text
        assert "connect-src 'self'" in docs.headers["Content-Security-Policy"]
        assert "script-src 'nonce-" in docs.headers["Content-Security-Policy"]
        nonce = docs.headers["Content-Security-Policy"].split("'nonce-", 1)[1].split("'", 1)[0]
        assert f'<script nonce="{nonce}">' in docs.text
        assert docs.text.count('integrity="sha384-') == 2
        assert docs.text.count('crossorigin="anonymous"') == 2
        assert "swagger-ui-dist@5.31.0" in docs.text
        spec = client.get("/openapi.json").json()
        assert set(spec["paths"]) == {"/v1/chat", "/v1/access", "/v1/health"}
        assert spec["components"]["securitySchemes"]["ReviewerBearer"] == {"type": "http", "scheme": "bearer"}
        chat = spec["paths"]["/v1/chat"]["post"]
        assert chat["security"] == [{"ReviewerBearer": []}]
        assert chat["requestBody"]["content"]["application/json"]["schema"] == ChatQuestion.model_json_schema()
        assert chat["responses"]["422"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ErrorResponse"}
        assert "Retry-After" in chat["responses"]["429"]["headers"]
        assert "X-Request-ID" in chat["responses"]["200"]["headers"]
        assert str(storage.path) not in json.dumps(spec)
        assert {route.path for route in app.routes} == {
            "/", "/docs", "/openapi.json", "/static/styles.css", "/static/chat.js", *spec["paths"],
        }
        for path in ("/admin", "/v1/transcripts", "/v1/tokens", "/metrics", "/docs/oauth2-redirect", "/redoc", "/v1/health/"):
            error(client.get(path), 404, "not_found")
        method = client.get("/v1/chat")
        error(method, 405, "method_not_allowed")
        assert method.headers["Allow"] == "POST"


async def raw_request(app, auth, receive, send_hook=None, path="/v1/chat"):
    messages = []
    headers = {"Content-Type": "application/json", **auth}
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "scheme": "http", "http_version": "1.1", "method": "POST" if path.endswith("chat") else "GET",
        "path": path, "raw_path": path.encode("ascii"), "query_string": b"", "root_path": "",
        "headers": [(key.lower().encode("ascii"), value.encode("ascii")) for key, value in headers.items()],
        "server": ("test", 80), "client": ("127.0.0.1", 1),
    }

    async def send(message):
        if send_hook is not None:
            await send_hook(message)
        messages.append(message)

    await app(scope, receive, send)
    return messages


def receive_chunks(*chunks):
    messages = iter(chunks)
    finished = asyncio.Event()
    remaining = len(chunks)

    async def receive():
        nonlocal remaining
        if remaining == 0:
            await finished.wait()
            pytest.fail("No more messages expected")
        remaining -= 1
        return {"type": "http.request", "body": next(messages), "more_body": remaining > 0}
    return receive


def from_frames(frames):
    start, body = frames
    return httpx.Response(start["status"], headers=start["headers"], content=body["body"])


async def eventually(predicate):
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.01)


@pytest.mark.parametrize("declared", [None, "3"])
def test_stream_exceeds_limit_independent_of_content_length(settings, fake_provider, declared):
    storage, _, auth = ledger(settings)
    if declared is not None:
        auth["Content-Length"] = declared

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        async with app.router.lifespan_context(app):
            frames = await raw_request(app, auth, receive_chunks(b" " * 8192, b" " * 8193))
        error(from_frames(frames), 413, "body_too_large")

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)
    assert sql(storage, "SELECT count(*) FROM rate_events") == [(0,)]


def test_slow_stream_counts_against_ingress_deadline(settings, fake_provider):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        first = True

        async def receive():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"{", "more_body": True}
            await asyncio.Event().wait()

        async with app.router.lifespan_context(app):
            started = monotonic()
            response = from_frames(await raw_request(app, auth, receive))
            assert 0.85 <= monotonic() - started < 2
            error(response, 504, "request_timeout")

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)
    assert sql(storage, "SELECT count(*) FROM rate_events") == [(0,)]


@pytest.mark.parametrize("mode", ["timeout", "failure"])
def test_provider_failure_preserves_cost_and_returns_safe_http(settings, mode):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)
    calls = 0

    class Provider:
        async def generate(self, prompt):
            nonlocal calls
            calls += 1
            if mode == "timeout":
                await asyncio.sleep(10)
            raise RuntimeError("synthetic-secret-provider-error")

    with TestClient(api.create_app(settings=settings, provider=Provider())) as client:
        started = monotonic()
        response = client.post("/v1/chat", headers=auth, json=QUESTION)
        if mode == "timeout":
            assert 0.60 <= monotonic() - started < 1.6
            error(response, 504, "request_timeout")
        else:
            error(response, 503, "service_unavailable")
        assert "synthetic-secret-provider-error" not in response.text
    assert calls == 1 and usage(storage) == (1, 50_000)
    assert sql(storage, "SELECT outcome FROM attempts") == [(mode if mode == "timeout" else "provider_error",)]


def test_real_sqlite_lock_is_deadline_bounded_and_event_loop_remains_responsive(settings, fake_provider, monkeypatch):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        async with app.router.lifespan_context(app):
            loop = asyncio.get_running_loop()
            entered = asyncio.Event()
            prepare = app.state.storage.prepare_chat

            def marked_prepare(*args, **kwargs):
                loop.call_soon_threadsafe(entered.set)
                return prepare(*args, **kwargs)

            monkeypatch.setattr(app.state.storage, "prepare_chat", marked_prepare)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                with closing(sqlite3.connect(storage.path, isolation_level=None)) as locker:
                    locker.execute("BEGIN IMMEDIATE")
                    started = monotonic()
                    blocked = asyncio.create_task(client.post("/v1/chat", headers=auth, json=QUESTION))
                    await asyncio.wait_for(entered.wait(), 0.5)
                    shell = await asyncio.wait_for(client.get("/"), 0.5)
                    assert shell.status_code == 200 and not blocked.done()
                    error(await blocked, 504, "request_timeout")
                    assert 0.85 <= monotonic() - started < 2

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


def test_worker_capacity_remains_occupied_after_http_timeout(settings, fake_provider, monkeypatch):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        started = []
        release = Event()
        async with app.router.lifespan_context(app):
            original = app.state.storage.prepare_chat

            def delayed(*args, **kwargs):
                started.append(1)
                release.wait(5)
                return original(*args, **kwargs)

            monkeypatch.setattr(app.state.storage, "prepare_chat", delayed)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                pending = []
                try:
                    pending = [asyncio.create_task(client.post("/v1/chat", headers=auth, json=QUESTION))
                               for _ in range(8)]
                    await eventually(lambda: app.state.worker._normal_jobs == 8 and len(started) == 4)
                    error(await client.post("/v1/chat", headers=auth, json=QUESTION), 503, "service_unavailable")
                    for response in await asyncio.gather(*pending):
                        error(response, 504, "request_timeout")
                    assert app.state.worker._normal_jobs == 4
                    assert len(started) == 4
                finally:
                    release.set()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                await eventually(lambda: app.state.worker._normal_jobs == 0)
        assert len(started) == 4

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)
    assert sql(storage, "SELECT count(*) FROM rate_events") == [(0,)]


def test_late_audit_commit_does_not_send_http_success(settings, fake_provider, monkeypatch):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)
    release = Event()
    entered = Event()

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        async with app.router.lifespan_context(app):
            original = app.state.storage._transaction

            @contextmanager
            def delayed_commit(name, **kwargs):
                with original(name, **kwargs) as db:
                    yield db
                    if name == "finalization":
                        entered.set()
                        release.wait(5)

            monkeypatch.setattr(app.state.storage, "_transaction", delayed_commit)
            try:
                request = receive_chunks(json.dumps(QUESTION).encode())
                started = monotonic()
                response = from_frames(await raw_request(app, auth, request))
                assert 0.85 <= monotonic() - started < 2
                assert entered.is_set()
                error(response, 504, "request_timeout")
                assert sql(storage, "SELECT outcome FROM attempts") == [("pending",)]
            finally:
                release.set()
            await eventually(lambda: app.state.worker._normal_jobs == 0)
        assert sql(storage, "SELECT outcome FROM attempts") == [("success",)]
        assert sql(storage, "SELECT answer FROM question_audit") == [(UNKNOWN,)]

    asyncio.run(verify())
    assert fake_provider.calls == 1 and usage(storage) == (1, 50_000)


def test_disconnect_during_worker_wait_never_dispatches(settings, fake_provider, monkeypatch):
    storage, _, auth = ledger(settings)
    events = []
    release = Event()

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider,
                             event_sink=lambda _, **fields: events.append(fields))
        async with app.router.lifespan_context(app):
            loop = asyncio.get_running_loop()
            entered = asyncio.Event()
            original = app.state.storage.prepare_chat

            def delayed(*args, **kwargs):
                loop.call_soon_threadsafe(entered.set)
                release.wait(5)
                return original(*args, **kwargs)

            monkeypatch.setattr(app.state.storage, "prepare_chat", delayed)
            first = True

            async def receive():
                nonlocal first
                if first:
                    first = False
                    return {"type": "http.request", "body": json.dumps(QUESTION).encode()}
                await entered.wait()
                return {"type": "http.disconnect"}

            try:
                assert await raw_request(app, auth, receive) == []
                assert app.state.worker._normal_jobs == 1
                await eventually(lambda: not app.state.operations)
            finally:
                release.set()
            await eventually(lambda: app.state.worker._normal_jobs == 0)
        assert events[0]["delivery"] == "not_attempted" and events[0]["outcome"] == "interrupted"

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


def test_disconnect_during_provider_cancels_and_preserves_audit(settings):
    storage, _, auth = ledger(settings)

    async def verify():
        entered = asyncio.Event()
        cancelled = asyncio.Event()

        class Provider:
            async def generate(self, prompt):
                entered.set()
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.set()

        app = api.create_app(settings=settings, provider=Provider())
        async with app.router.lifespan_context(app):
            first = True

            async def receive():
                nonlocal first
                if first:
                    first = False
                    return {"type": "http.request", "body": json.dumps(QUESTION).encode()}
                await entered.wait()
                return {"type": "http.disconnect"}

            assert await raw_request(app, auth, receive) == []
            await eventually(lambda: not app.state.operations)
            assert cancelled.is_set()

    asyncio.run(verify())
    assert sql(storage, "SELECT outcome FROM attempts") == [("cancelled",)]
    assert usage(storage) == (1, 50_000)


def test_billing_stop_cancels_active_provider_and_blocks_stale_check(settings, monkeypatch):
    storage, _, auth = ledger(settings)
    unblocked = Event()

    async def verify():
        entered = asyncio.Event()
        release_violation = asyncio.Event()
        cancelled = asyncio.Event()
        stale_check = asyncio.Event()
        calls = 0

        class Provider:
            async def generate(self, prompt):
                nonlocal calls
                calls += 1
                if calls == 1:
                    entered.set()
                    await release_violation.wait()
                    return ProviderOutput('{"status":"unknown","claims":[]}', {"promptTokenCount": 300_000})
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.set()

        stopped = api.create_app(settings=settings, provider=Provider())
        async with stopped.router.lifespan_context(stopped):
            loop = asyncio.get_running_loop()
            original = stopped.state.storage._check_dispatch_stop
            checks = []

            def delayed_stop(reservation):
                original(reservation)
                checks.append(1)
                if len(checks) == 3:
                    loop.call_soon_threadsafe(stale_check.set)
                    unblocked.wait(5)

            monkeypatch.setattr(stopped.state.storage, "_check_dispatch_stop", delayed_stop)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=stopped), base_url="http://test") as client:
                running = []
                try:
                    running.append(asyncio.create_task(client.post("/v1/chat", headers=auth, json=QUESTION)))
                    await asyncio.wait_for(entered.wait(), 1)
                    running.append(asyncio.create_task(client.post("/v1/chat", headers=auth, json=QUESTION)))
                    await eventually(lambda: calls == 2)
                    running.append(asyncio.create_task(client.post("/v1/chat", headers=auth, json=QUESTION)))
                    await asyncio.wait_for(stale_check.wait(), 1)
                    release_violation.set()
                    for request in running:
                        error(await asyncio.wait_for(asyncio.shield(request), 2), 503, "service_unavailable")
                    assert cancelled.is_set()
                    error(await client.post("/v1/chat", headers=auth, json=QUESTION), 503, "service_unavailable")
                finally:
                    unblocked.set()
                    release_violation.set()
                    for request in running:
                        if not request.done():
                            request.cancel()
                    if running:
                        await asyncio.gather(*running, return_exceptions=True)
        assert calls == 2

    asyncio.run(verify())
    assert usage(storage) == (3, 150_000)
    assert sql(storage, "SELECT stopped FROM budget") == [(1,)]
    assert sql(storage, "SELECT outcome FROM attempts ORDER BY rowid") == [
        ("bound_violation",), ("cancelled",), ("cancelled",),
    ]


def test_response_delivery_deadline_does_not_start_second_response(settings, fake_provider):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)
    events = []

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider,
                             event_sink=lambda _, **fields: events.append(fields))

        async def block_body(message):
            if message["type"] == "http.response.body":
                await asyncio.Event().wait()

        async with app.router.lifespan_context(app):
            before = monotonic()
            frames = await raw_request(app, auth, receive_chunks(json.dumps(QUESTION).encode()), block_body)
            assert 0.85 <= monotonic() - before < 2
            assert len(frames) == 1 and frames[0]["status"] == 200

    asyncio.run(verify())
    assert events[0]["outcome"] == "timeout" and events[0]["delivery"] == "attempted"
    assert sql(storage, "SELECT outcome FROM attempts") == [("success",)]


def test_secret_hygiene_and_unexpected_failure(settings, capsys, caplog, monkeypatch):
    storage, issued, auth = ledger(settings)

    class Provider:
        async def generate(self, prompt):
            raise RuntimeError("synthetic-provider-secret-marker")

    app = api.create_app(settings=settings, provider=Provider())
    with TestClient(app) as client:
        error(client.post("/v1/chat", headers=auth, json=QUESTION), 503, "service_unavailable")
        error(client.get("/private-path-secret-marker?token=query-secret-marker"), 404, "not_found")
        error(client.post("/v1/chat", headers=auth, json={
            "message": "Pytanie", "bad": "body-secret-marker",
        }), 422, "invalid_question")

        def unexpected(*args, **kwargs):
            raise RuntimeError("synthetic-worker-secret-marker")

        monkeypatch.setattr(app.state.storage, "admit", unexpected)
        error(client.get("/v1/access", headers=auth), 503, "service_unavailable")
    output = capsys.readouterr().out + caplog.text
    assert "request_completed" in output and "provider_error" in output
    for secret in (issued.token, "synthetic-provider-secret-marker", "private-path-secret-marker",
                   "query-secret-marker", "body-secret-marker", "synthetic-worker-secret-marker",
                   QUESTION["message"]):
        assert secret not in output
    assert sql(storage, "SELECT answer FROM question_audit") == [(None,)]


def test_logging_sink_failure_does_not_change_success_or_audit(settings, fake_provider, monkeypatch):
    storage, _, auth = ledger(settings)

    def broken_sink(*args, **kwargs):
        raise RuntimeError("sensitive log exception")

    monkeypatch.setattr("structlog.get_logger", broken_sink)
    app = api.create_app(settings=settings, provider=fake_provider, event_sink=broken_sink)
    with TestClient(app) as client:
        response = client.post("/v1/chat", headers=auth, json=QUESTION)
        assert response.status_code == 200 and response.json()["answer"] == UNKNOWN
    assert usage(storage) == (1, 50_000) and fake_provider.calls == 1
    assert sql(storage, "SELECT status,answer FROM question_audit") == [("unknown", UNKNOWN)]


def test_concurrent_worker_context_matches_request_and_audit(settings, fake_provider, monkeypatch):
    storage, _, auth = ledger(settings)
    ids = []

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        async with app.router.lifespan_context(app):
            original = app.state.storage.prepare_chat

            def capture(token, request_id, body):
                ids.append((request_id, current_request_id()))
                return original(token, request_id, body)

            monkeypatch.setattr(app.state.storage, "prepare_chat", capture)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                responses = await asyncio.gather(*(
                    client.post("/v1/chat", headers={**auth, "X-Request-ID": "same-untrusted-id"}, json=QUESTION)
                    for _ in range(4)
                ))
        assert all(response.status_code == 200 for response in responses)
        returned = {response.json()["request_id"] for response in responses}
        assert len(returned) == 4 and "same-untrusted-id" not in returned
        assert set(ids) == {(request_id, request_id) for request_id in returned}
        assert set(sql(storage, "SELECT request_id FROM question_audit")) == {(value,) for value in returned}

    asyncio.run(verify())
    assert current_request_id() is None


def test_http_replayed_prepared_work_cannot_dispatch_again(settings, fake_provider, monkeypatch):
    storage, _, auth = ledger(settings)
    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        prepares = app.state.storage.prepare_chat
        saved = []

        def same_reservation(*args, **kwargs):
            if not saved:
                saved.append(prepares(*args, **kwargs))
            return saved[0]

        monkeypatch.setattr(app.state.storage, "prepare_chat", same_reservation)
        assert client.post("/v1/chat", headers=auth, json=QUESTION).status_code == 200
        error(client.post("/v1/chat", headers=auth, json=QUESTION), 503, "service_unavailable")
    assert fake_provider.calls == 1 and usage(storage) == (1, 50_000)


def test_mid_body_disconnect_has_no_admission(settings, fake_provider):
    storage, _, auth = ledger(settings)

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)
        chunks = iter([
            {"type": "http.request", "body": b"{", "more_body": True},
            {"type": "http.disconnect"},
        ])

        async def receive():
            return next(chunks)

        async with app.router.lifespan_context(app):
            assert await raw_request(app, auth, receive) == []

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)
    assert sql(storage, "SELECT count(*) FROM rate_events") == [(0,)]


def test_transport_receive_failure_is_controlled(settings, fake_provider):
    storage, _, auth = ledger(settings)

    async def verify():
        app = api.create_app(settings=settings, provider=fake_provider)

        async def receive():
            raise RuntimeError("synthetic transport exception secret")

        async with app.router.lifespan_context(app):
            response = from_frames(await raw_request(app, auth, receive))
            error(response, 503, "service_unavailable")
            assert "synthetic transport exception secret" not in response.text

    asyncio.run(verify())
    assert fake_provider.calls == 0 and usage(storage) == (0, 0)


def test_deadline_crossed_during_asgi_response_start_withholds_body(settings, fake_provider, monkeypatch):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)
    events = []
    elapsed_jump = 0

    async def verify():
        nonlocal elapsed_jump
        app = api.create_app(settings=settings, provider=fake_provider,
                             event_sink=lambda _, **fields: events.append(fields))
        monkeypatch.setattr(api, "monotonic", lambda: monotonic() + elapsed_jump)

        async def late_start(message):
            nonlocal elapsed_jump
            if message["type"] == "http.response.start":
                elapsed_jump = 2

        async with app.router.lifespan_context(app):
            frames = await raw_request(app, auth, receive_chunks(json.dumps(QUESTION).encode()), late_start)
            assert len(frames) == 1 and frames[0]["status"] == 200

    asyncio.run(verify())
    assert events[0]["outcome"] == "timeout" and events[0]["delivery"] == "attempted"
    assert sql(storage, "SELECT outcome FROM attempts") == [("success",)]


@pytest.mark.parametrize("waiter", ["deadline", "disconnect"])
def test_queued_violation_persists_after_http_waiter_is_gone(settings, waiter):
    settings = settings.model_copy(update={"timeout_seconds": 1})
    storage, _, auth = ledger(settings)
    started, release = Event(), Event()
    calls = 0

    class Provider:
        async def generate(self, prompt):
            nonlocal calls
            calls += 1
            return ProviderOutput('{"status":"unknown","claims":[]}', {"promptTokenCount": 300_000})

    def occupy_lane(_reservation):
        started.set()
        return release.wait(5)

    async def verify():
        app = api.create_app(settings=settings, provider=Provider())
        async with app.router.lifespan_context(app):
            worker = app.state.worker
            blocker = worker.submit_billing_stop(
                Reservation(*(str(uuid4()) for _ in range(3)), 50_000), occupy_lane,
            )
            try:
                await eventually(started.is_set)
                if waiter == "deadline":
                    response = from_frames(await raw_request(
                        app, auth, receive_chunks(json.dumps(QUESTION).encode()),
                    ))
                    error(response, 504, "request_timeout")
                    # Keep the queue occupied past the former two-second job budget.
                    await asyncio.sleep(1.15)
                else:
                    first = True

                    async def receive():
                        nonlocal first
                        if first:
                            first = False
                            return {"type": "http.request", "body": json.dumps(QUESTION).encode()}
                        await eventually(lambda: len(worker._billing_stops) == 2)
                        return {"type": "http.disconnect"}

                    assert await raw_request(app, auth, receive) == []
                await eventually(lambda: not app.state.operations)
                assert len(worker._billing_stops) == 2
                assert sql(storage, "SELECT stopped FROM budget") == [(0,)]
                assert sql(storage, "SELECT outcome FROM attempts") == [("pending",)]
                # The latch still blocks new work even though neither write has begun.
                blocked = from_frames(await raw_request(app, auth, receive_chunks(json.dumps(QUESTION).encode())))
                error(blocked, 503, "service_unavailable")
            finally:
                release.set()
            assert await blocker
            await eventually(lambda: not worker._billing_stops)
        assert sql(storage, "SELECT stopped FROM budget") == [(1,)]
        assert storage.path.with_suffix(".db.billing-stop").is_file()
        assert sql(storage, "SELECT outcome FROM attempts") == [("bound_violation",)]
        assert sql(storage, "SELECT answer FROM question_audit") == [(None,)]

    asyncio.run(verify())
    assert calls == 1 and usage(storage) == (1, 50_000)


def test_billing_stop_runs_while_default_executor_is_blocked():
    started, release = Event(), Event()

    def occupy_executor():
        started.set()
        return release.wait(5)

    async def verify():
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
        normal_work = loop.run_in_executor(None, occupy_executor)
        worker = DatabaseWorker()
        try:
            await eventually(started.is_set)
            reservation = Reservation(*(str(uuid4()) for _ in range(3)), 50_000)
            critical = worker.submit_billing_stop(reservation, lambda _: started.is_set())
            assert await asyncio.wait_for(asyncio.shield(critical), timeout=1)
            assert not normal_work.done()
        finally:
            release.set()
            await normal_work
            await worker.close()

    asyncio.run(verify())


def test_critical_queue_refusal_and_unstarted_job_are_reported(monkeypatch, capsys):
    monkeypatch.setattr(storage_module, "MAX_BILLING_STOP_JOBS", 2)
    started, release = Event(), Event()

    def occupy_lane(_reservation):
        started.set()
        return release.wait(5)

    def reservation():
        return Reservation(*(str(uuid4()) for _ in range(3)), 50_000)

    async def verify():
        worker = DatabaseWorker()
        first = worker.submit_billing_stop(reservation(), occupy_lane)
        try:
            await eventually(started.is_set)
            queued = reservation()
            expired = worker.submit_billing_stop(queued, lambda _: pytest.fail("Queued job executed"))
            excess = reservation()
            with pytest.raises(ControlError, match="^service_unavailable$"):
                worker.submit_billing_stop(excess, lambda _: True)
            expired.cancel()
            with pytest.raises(asyncio.CancelledError):
                await expired
        finally:
            release.set()
        assert await first
        await worker.close()
        return queued.id, excess.id

    queued_id, excess_id = asyncio.run(verify())
    logs = capsys.readouterr().out.splitlines()
    assert any("billing_stop_work" in line and "not_executed" in line and queued_id in line for line in logs)
    assert any("billing_stop_work" in line and "not_accepted" in line and excess_id in line for line in logs)


@pytest.mark.parametrize("action", ["closure", "revocation"])
@pytest.mark.parametrize("commit", ["before_snapshot", "after_snapshot"])
def test_owner_process_change_and_reserved_dispatch_boundary(settings, fake_provider, monkeypatch, action, commit):
    storage, issued, auth = ledger(settings)
    command = ["revoke-token", "--id", issued.credential.id] if action == "revocation" else [
        "purge-audit", "--evaluation-closed-at", (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
    ]
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(value for value in sys.path if value),
        "ACA_ENVIRONMENT": "test", "ACA_PROVIDER": "fake", "ACA_PAID_CALLS_ENABLED": "false",
        "ACA_DATABASE_PATH": str(settings.database_path), "ACA_FIXED_COST_MICROUSD": "50000",
    }

    owner_exit_codes = []

    def change_administrative_state():
        result = subprocess.run(
            [sys.executable, "-m", "candidate_agent.ops", *command],
            env=env, capture_output=True, timeout=5,
        )
        owner_exit_codes.append(result.returncode)

    app = api.create_app(settings=settings, provider=fake_provider)
    with TestClient(app) as client:
        check = app.state.storage._check_dispatch_stop

        def check_with_owner_change(reservation):
            if commit == "before_snapshot":
                change_administrative_state()
            check(reservation)
            if commit == "after_snapshot":
                change_administrative_state()

        monkeypatch.setattr(app.state.storage, "_check_dispatch_stop", check_with_owner_change)
        response = client.post("/v1/chat", headers=auth, json=QUESTION)
        assert owner_exit_codes == [0]
        if commit == "before_snapshot":
            error(response, 503, "service_unavailable")
        else:
            assert response.status_code == 200 and response.json()["answer"] == UNKNOWN
        error(client.post("/v1/chat", headers=auth, json=QUESTION), 401, "invalid_credential")
        error(client.get("/v1/access", headers=auth), 401, "invalid_credential")
    assert fake_provider.calls == int(commit == "after_snapshot")
    assert usage(storage) == (1, 50_000)
    assert sql(storage, "SELECT outcome FROM attempts") == [
        ("success" if commit == "after_snapshot" else "provider_error",),
    ]


def test_lifespan_reports_blocked_audit_and_critical_stop_without_cancelling_them(
    settings, monkeypatch, capsys,
):
    storage, _, auth = ledger(settings)
    audit_started, stop_started, release = Event(), Event(), Event()
    monkeypatch.setattr(storage_module, "DATABASE_SHUTDOWN_GRACE_SECONDS", 0.02)

    class Provider:
        async def generate(self, prompt):
            if audit_started.is_set():
                return ProviderOutput('{"status":"unknown","claims":[]}', {"promptTokenCount": 300_000})
            return ProviderOutput('{"status":"unknown","claims":[]}')

    async def verify():
        app = api.create_app(settings=settings, provider=Provider())
        request_body = json.dumps(QUESTION).encode()
        requests = []
        try:
            async with app.router.lifespan_context(app):
                finalize = app.state.storage.finalize
                marker = app.state.storage._persist_stop_marker

                def delayed_audit(reservation, **kwargs):
                    if kwargs["outcome"] == "success":
                        audit_started.set()
                        release.wait(5)
                    return finalize(reservation, **kwargs)

                def delayed_marker():
                    stop_started.set()
                    release.wait(5)
                    return marker()

                monkeypatch.setattr(app.state.storage, "finalize", delayed_audit)
                monkeypatch.setattr(app.state.storage, "_persist_stop_marker", delayed_marker)
                requests.append(asyncio.create_task(raw_request(app, auth, receive_chunks(request_body))))
                await eventually(audit_started.is_set)
                requests.append(asyncio.create_task(raw_request(app, auth, receive_chunks(request_body))))
                await eventually(stop_started.is_set)
            assert not app.state.accepting
            assert app.state.worker._normal_jobs == 1
            assert len(app.state.worker._billing_stops) == 1
            assert sql(storage, "SELECT outcome FROM attempts ORDER BY rowid") == [("pending",), ("pending",)]
            error(from_frames(await raw_request(app, auth, receive_chunks(request_body))), 503, "service_unavailable")
            for frames in await asyncio.gather(*requests):
                error(from_frames(frames), 503, "service_unavailable")
        finally:
            release.set()
        await eventually(lambda: not app.state.worker._normal_jobs and not app.state.worker._billing_stops)

    asyncio.run(verify())
    assert usage(storage) == (2, 100_000)
    assert sql(storage, "SELECT stopped FROM budget") == [(1,)]
    assert sql(storage, "SELECT outcome FROM attempts ORDER BY rowid") == [("success",), ("bound_violation",)]
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(event["event"] == "database_shutdown" and event["pending_jobs"] == 1 for event in events)
    stop_attempt = sql(storage, "SELECT id FROM attempts WHERE outcome='bound_violation'")[0][0]
    assert any(event["event"] == "billing_stop_work"
               and event["outcome"] == "shutdown_unfinished"
               and event["attempt_id"] == stop_attempt for event in events)


@pytest.mark.parametrize("marker_failure", [False, True])
def test_critical_stop_failure_reports_durability_and_keeps_latch(settings, monkeypatch, capsys, marker_failure):
    storage, _, auth = ledger(settings)

    class Provider:
        async def generate(self, prompt):
            return ProviderOutput('{"status":"unknown","claims":[]}', {"promptTokenCount": 300_000})

    app = api.create_app(settings=settings, provider=Provider())
    with TestClient(app) as client:
        transaction = app.state.storage._transaction

        @contextmanager
        def fail_sqlite_stop(operation, **kwargs):
            if operation == "billing_stop":
                raise ControlError("service_unavailable")
            with transaction(operation, **kwargs) as db:
                yield db

        def fail_marker():
            raise OSError("synthetic filesystem error detail")

        monkeypatch.setattr(app.state.storage, "_transaction", fail_sqlite_stop)
        if marker_failure:
            monkeypatch.setattr(app.state.storage, "_persist_stop_marker", fail_marker)
        response = client.post("/v1/chat", headers=auth, json=QUESTION)
        error(response, 503, "service_unavailable")
        error(client.post("/v1/chat", headers=auth, json=QUESTION), 503, "service_unavailable")

    output = capsys.readouterr().out
    events = [json.loads(line) for line in output.splitlines()]
    matching = [event for event in events if event["request_id"] == response.headers["X-Request-ID"]]
    expected = "durable_stop_failed" if marker_failure else "sqlite_stop_write_failed"
    assert any(event["event"] == "billing_stop" and event["outcome"] == expected for event in matching)
    assert any(event["event"] == "billing_stop_work" and event["outcome"] == "failed" for event in matching)
    assert "synthetic filesystem error detail" not in output
    assert storage.path.with_suffix(".db.billing-stop").is_file() == (not marker_failure)
    assert sql(storage, "SELECT stopped FROM budget") == [(0,)]
    assert sql(storage, "SELECT outcome FROM attempts") == [("pending",)]
    assert usage(storage) == (1, 50_000)
