"""Paid release controls against temporary ledgers and mocked Gemini networking."""
import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from threading import Barrier, Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from candidate_agent import agent, storage as storage_module
from candidate_agent.app import create_app
from candidate_agent.config import ConfigurationError, PAID_HOST, Settings
from candidate_agent.ops import main
from candidate_agent.security import ControlError
from candidate_agent.storage import DatabaseWorker, Storage
from test_agent import approved_fixture, write_profile  # noqa: F401
from test_gemini_demo import Chunks
from test_gemini_transport import envelope
from test_storage import sql

PEER = "172.30.114.2"
QUESTION = b'{"message":"Jakie doswiadczenie opisuje CV kandydata?"}'


@pytest.fixture
def legacy(tmp_path):
    settings = Settings(environment="test", database_path=tmp_path / "ledger.db", fixed_cost_microusd=50_000)
    Storage.initialize(settings)
    ledger = Storage(settings)
    token = ledger.create_token().token
    prepared = ledger.prepare_chat(token, str(uuid4()), QUESTION)
    ledger.finalize(prepared.reservation, outcome="provider_error")
    return ledger, token


@pytest.fixture
def paid_settings(legacy, approved_fixture, write_profile, monkeypatch):
    profile = write_profile(approved_fixture)
    monkeypatch.setattr(agent, "_APPROVED_PROFILE_SHA256", sha256(profile.read_bytes()).hexdigest())
    return Settings(
        environment="production", provider="gemini", paid_calls_enabled=True,
        gemini_release="paid_candidate_standard", gemini_profile="candidate",
        gemini_candidate_data_authorized=True, provider_api_key="test-key",
        model="gemini-3.1-flash-lite", caddy_peer_ip=PEER, database_path=legacy[0].path,
        profile_path=profile, fixed_cost_microusd=500_000,
        max_billable_input_tokens=16_384, max_billable_output_tokens=1_000,
    )


@pytest.fixture
def paid(legacy, paid_settings):
    legacy[0].transition_to_paid(expected_calls=1, expected_units=50_000)
    return Storage(paid_settings)


@pytest.mark.parametrize("changes", [
    {"gemini_free_tier_confirmed": True}, {"gemini_synthetic_accounting_approved": True},
    {"gemini_candidate_data_authorized": False}, {"gemini_profile": "synthetic"},
    {"fixed_cost_microusd": 499_999}, {"global_max_cost_microusd": 4_999_999},
    {"global_max_calls": 99}, {"default_token_calls": 51},
    {"caddy_peer_ip": "127.0.0.1"}, {"caddy_peer_ip": "8.8.8.8"}, {"caddy_peer_ip": None},
    {"max_billable_output_tokens": 1_001},
])
def test_paid_configuration_rejects_mixed_modes_and_unapproved_policy(paid_settings, changes):
    with pytest.raises(ValidationError):
        Settings.model_validate({**paid_settings.model_dump(), "provider_api_key": "test-key", **changes})


def test_transition_preserves_rows_and_blocks_legacy_writers(legacy, paid_settings):
    old, legacy_token = legacy
    with pytest.raises(ControlError, match="service_unavailable"):
        Storage(paid_settings)
    rows = {table: sql(old, f"SELECT * FROM {table}") for table in (
        "attempts", "credentials", "question_audit",
    )}
    with pytest.raises(ControlError, match="unexpected_ledger_totals"):
        old.transition_to_paid(expected_calls=0, expected_units=0)
    assert Storage(old.settings).accounting_summary()["lifetime_attempts"] == 1
    old.transition_to_paid(expected_calls=1, expected_units=50_000)
    for table, before in rows.items():
        assert sql(old, f"SELECT * FROM {table}") == before
    for operation in (lambda: Storage(old.settings), lambda: old.prepare_chat(legacy_token, str(uuid4()), QUESTION)):
        with pytest.raises(ControlError, match="service_unavailable"):
            operation()
    ledger = Storage(paid_settings)
    assert ledger.accounting_summary() | {"ledger_id": None} == {
        "lifetime_attempts": 1, "synthetic_attempts": 1, "synthetic_units": 50_000,
        "paid_attempts": 0, "paid_reserved_microusd": 0, "stopped": False,
        "ledger_id": None, "worker_active": False,
    }
    with pytest.raises(ControlError, match="invalid_credential"):
        ledger.authenticate(legacy_token)


def test_transition_rolls_back_ddl_on_mid_transaction_failure(legacy, monkeypatch):
    ledger, _ = legacy
    def fail_uuid():
        raise RuntimeError("transition interrupted")
    monkeypatch.setattr(storage_module, "uuid4", fail_uuid)
    with pytest.raises(RuntimeError, match="transition interrupted"):
        ledger.transition_to_paid(expected_calls=1, expected_units=50_000)
    assert Storage(ledger.settings).accounting_summary()["synthetic_units"] == 50_000
    assert sql(ledger, "SELECT name FROM sqlite_schema WHERE name LIKE 'paid_%'") == []


def test_single_use_startup_lock_configuration_and_crash(paid):
    with pytest.raises(ControlError, match="paid_attestation_required"):
        paid.authorize_paid_start(billing_attested=False)
    nonce = paid.authorize_paid_start(billing_attested=True)
    changed = Storage(paid.settings.model_copy(update={"timeout_seconds": 59}))
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        changed.start_paid_worker(nonce)
    with closing(sqlite3.connect(paid.path)) as source, closing(sqlite3.connect(paid.path.with_suffix(".copy"))) as target:
        source.backup(target)
    clone = Storage(paid.settings.model_copy(update={"database_path": paid.path.with_suffix(".copy")}))
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        clone.start_paid_worker(nonce)
    paid.start_paid_worker(nonce)
    peer = Storage(paid.settings)
    for operation in (lambda: peer.start_paid_worker(nonce), lambda: peer.authorize_paid_start(billing_attested=True)):
        with pytest.raises(ControlError, match="paid_startup_blocked"):
            operation()
    paid.finish_paid_worker()
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        peer.start_paid_worker(nonce)
    peer.start_paid_worker(peer.authorize_paid_start(billing_attested=True))
    # Drop only the OS lock, leaving the marker that a killed worker would leave.
    storage_module.os.close(peer._paid_lock_fd)
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        paid.authorize_paid_start(billing_attested=True)


def test_expired_startup_nonce(paid):
    now = [paid.clock()]
    paid.clock = lambda: now[0]
    nonce = paid.authorize_paid_start(billing_attested=True)
    now[0] += 300_000
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        paid.start_paid_worker(nonce)


def test_paid_ledger_permanent_ceiling_and_concurrent_final_slot(paid):
    with pytest.raises(ControlError, match="invalid_token_options"):
        paid.create_token(max_calls=51)
    issued = paid.create_token(max_calls=7)
    with pytest.raises(ControlError, match="service_unavailable"):
        paid.prepare_chat(issued.token, str(uuid4()), QUESTION)
    paid.start_paid_worker(paid.authorize_paid_start(billing_attested=True))
    try:
        # Distinct credentials keep rate admission independent of the global test.
        for _ in range(7):
            token = paid.create_token(max_calls=1).token
            prepared = paid.prepare_chat(token, str(uuid4()), QUESTION)
            assert prepared.reservation.reserved_microusd == 500_000
            paid.finalize(prepared.reservation, outcome="timeout")
        entrants = Barrier(2)
        tokens = [paid.create_token(max_calls=1).token for _ in range(2)]
        def reserve(token):
            entrants.wait(timeout=5)
            try:
                return paid.prepare_chat(token, str(uuid4()), QUESTION).reservation.reserved_microusd
            except ControlError as exc:
                return exc.code
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(reserve, tokens))
        assert set(results) == {500_000, "global_call_limit"}
    finally:
        paid.finish_paid_worker()
    summary = Storage(paid.settings).accounting_summary()
    assert (summary["lifetime_attempts"], summary["paid_attempts"], summary["paid_reserved_microusd"]) == (9, 8, 4_000_000)
    assert summary["synthetic_units"] == 50_000


def paid_client(paid, nonce, peer=PEER, host=PAID_HOST):
    return TestClient(create_app(settings=paid.settings, paid_startup_nonce=nonce),
                      client=(peer, 1234), base_url=f"https://{host}")


@pytest.mark.parametrize(("invalid_answer", "expected_status"), [(False, 200), (True, 502)])
def test_paid_app_ingress_and_reservation_before_mock_network(
    paid, legacy, monkeypatch, invalid_answer, expected_status,
):
    calls = []
    if invalid_answer:
        result = envelope(text='{"status":"answered","answer":"Przykładowa odpowiedź.","evidence_ids":[]}')
    else:
        result = envelope()
        result.pop("usageMetadata")
    class Network(httpx.AsyncBaseTransport):
        def __init__(self, **kwargs):
            assert kwargs == {"verify": True, "trust_env": False, "retries": 0}
        async def handle_async_request(self, request):
            calls.append(request)
            assert paid.accounting_summary()["paid_reserved_microusd"] == 500_000
            return httpx.Response(200, stream=Chunks([json.dumps(result).encode()]))
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Network)
    issued = paid.create_token(max_calls=1)
    auth = {"Authorization": f"Bearer {issued.token}"}
    for peer, host in [("172.30.114.3", PAID_HOST), (PEER, "other.example")]:
        with paid_client(paid, paid.authorize_paid_start(billing_attested=True), peer, host) as client:
            response = client.get("/v1/health", headers={"X-Forwarded-For": PEER, "X-Forwarded-Host": PAID_HOST})
            assert response.status_code == 503
    with paid_client(paid, paid.authorize_paid_start(billing_attested=True)) as client:
        assert client.get("/v1/access").status_code == 401
        assert client.get("/v1/access", headers={"Authorization": f"Bearer {legacy[1]}"}).status_code == 401
        page = client.get("/").text
        description = client.get("/openapi.json").json()["info"]["description"]
        assert page.count("Zapytaj o doświadczenie") == 1 and "Tryb testowy" not in page
        assert "Przyjęte pytania i informacje z CV są przetwarzane przez Google Gemini." in page
        assert "Google Gemini Paid Services" not in page
        assert "Google Gemini Paid Services" in description
        assert "Zapisy aplikacji i kontrolowane kopie usuwamy najpóźniej 7 dni" in page
        for text in (page, description):
            for internal in ("500000", "0.3", "M6A", "rezerwacj", "rozlicze", "gemini-3.1-flash-lite"):
                assert internal not in text
        assert client.get("/v1/access", headers=auth).json()["remaining_queries"] == 1
        refusal = client.post("/v1/chat", headers=auth, json={"message": "Jaki jest prywatny adres kandydata?"})
        assert refusal.json()["status"] == "privacy_restricted"
        assert not calls
        reply = client.post("/v1/chat", headers=auth | {"Forwarded": "for=203.0.113.1"}, json=json.loads(QUESTION))
        assert reply.status_code == expected_status and reply.headers["Cache-Control"] == "no-store"
        if invalid_answer:
            assert reply.json()["error"]["code"] == "invalid_provider_response"
            assert "Przykładowa odpowiedź." not in reply.text
        assert client.post("/v1/chat", headers=auth, json=json.loads(QUESTION)).status_code == 429
        assert len(calls) == 1
    summary = paid.accounting_summary()
    assert summary["paid_attempts"] == 1 and summary["paid_reserved_microusd"] == 500_000
    assert not summary["stopped"]
    with pytest.raises(ConfigurationError):
        with TestClient(create_app(settings=paid.settings)):
            pytest.fail("Unattended startup accepted")


@pytest.mark.parametrize("failure", ["marker", "sqlite", "both"])
def test_paid_billing_stop_independent_writes_and_termination(paid, monkeypatch, failure):
    usage = {"promptTokenCount": 17_000, "candidatesTokenCount": 4, "totalTokenCount": 17_004}
    class Network(httpx.AsyncBaseTransport):
        def __init__(self, **kwargs):
            pass
        async def handle_async_request(self, request):
            data = envelope()
            data["usageMetadata"] = usage
            return httpx.Response(200, stream=Chunks([json.dumps(data).encode()]))
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Network)
    operations = []
    terminate = []
    def fail_marker(_self):
        operations.append("marker")
        raise OSError("test failure")
    def fail_sqlite(_self, _reservation):
        operations.append("sqlite")
        raise ControlError("service_unavailable")
    if failure in ("marker", "both"):
        monkeypatch.setattr(Storage, "_persist_stop_marker", fail_marker)
    if failure in ("sqlite", "both"):
        monkeypatch.setattr(Storage, "_persist_sqlite_stop", fail_sqlite)
    monkeypatch.setattr(DatabaseWorker, "_terminate_paid", staticmethod(lambda reason, *_: terminate.append(reason)))
    auth = {"Authorization": f"Bearer {paid.create_token(max_calls=2).token}"}
    with paid_client(paid, paid.authorize_paid_start(billing_attested=True)) as client:
        assert client.post("/v1/chat", headers=auth, json=json.loads(QUESTION)).status_code == 503
        assert client.post("/v1/chat", headers=auth, json=json.loads(QUESTION)).status_code == 503
    assert paid.accounting_summary()["paid_reserved_microusd"] == 500_000
    if failure == "both":
        assert set(operations) == {"marker", "sqlite"}
        assert terminate == ["durable_stop_unconfirmed"]
        assert sql(paid, "SELECT stopped FROM budget") == [(0,)]
        assert not paid.path.with_suffix(".db.billing-stop").exists()
    else:
        assert not terminate
        assert sql(paid, "SELECT outcome FROM attempts ORDER BY rowid")[-1] == ("bound_violation",)
        assert sql(paid, "SELECT stopped FROM budget") == [(int(failure == "marker"),)]
        assert paid.path.with_suffix(".db.billing-stop").exists() == (failure == "sqlite")


def test_paid_owner_commands_migrate_and_issue_authorization(
    legacy, paid_settings, tmp_path, monkeypatch, capsys,
):
    for key, value in paid_settings.model_dump(mode="json").items():
        if value is not None:
            monkeypatch.setenv(f"ACA_{key.upper()}", str(value))
    monkeypatch.setenv("ACA_PROVIDER_API_KEY", "test-key")
    assert main(["inspect-ledger", "--legacy"]) == 0
    assert json.loads(capsys.readouterr().out)["synthetic_units"] == 50_000
    assert main(["transition-paid", "--expected-calls", "1", "--expected-synthetic-units", "50000"]) == 0
    assert main(["inspect-ledger"]) == 0
    assert json.loads(capsys.readouterr().out)["paid_attempts"] == 0
    nonce_file = tmp_path / "startup"
    command = ["authorize-paid-start", "--active-paid-billing", "--prepaid-usd-5",
               "--automatic-reload-disabled", "--output", str(nonce_file)]
    with pytest.raises(SystemExit) as missing_flag:
        main(command)
    assert missing_flag.value.code == 2 and not nonce_file.exists()
    assert main(command + ["--project-cap-usd-5"]) == 0
    nonce = nonce_file.read_text().strip()
    assert nonce and nonce not in capsys.readouterr().out
    assert nonce_file.stat().st_mode & 0o777 == 0o600
    ledger = Storage(paid_settings)
    ledger.start_paid_worker(nonce)
    ledger.finish_paid_worker()


def test_paid_stop_deadline_does_not_wait_for_blocked_storage(paid, monkeypatch):
    release = Event()
    sqlite_started = Event()
    marker_started = Event()
    terminate = []
    def block_sqlite(_reservation):
        sqlite_started.set()
        release.wait(5)
        return True
    def block_marker():
        marker_started.set()
        release.wait(5)
    monkeypatch.setattr(paid, "_persist_sqlite_stop", block_sqlite)
    monkeypatch.setattr(paid, "_persist_stop_marker", block_marker)
    monkeypatch.setattr(storage_module, "BILLING_STOP_BUDGET_SECONDS", 0.1)
    monkeypatch.setattr(DatabaseWorker, "_terminate_paid", staticmethod(lambda reason, *_: terminate.append(reason)))

    async def verify():
        worker = DatabaseWorker(paid=True)
        reservation = storage_module.Reservation("attempt", "request", "credential", 500_000)
        try:
            with pytest.raises(ControlError, match="service_unavailable"):
                await asyncio.wait_for(worker.stop_paid_dispatch(paid, reservation), timeout=1)
            assert sqlite_started.is_set() and marker_started.is_set()
            assert terminate == ["durable_stop_unconfirmed"]
        finally:
            release.set()
            await worker.close()
    asyncio.run(verify())


def test_paid_billing_anomaly_cancels_peer_without_refund(paid, monkeypatch):
    peer_entered = Event()
    peer_cancelled = Event()
    class Network(httpx.AsyncBaseTransport):
        def __init__(self, **kwargs):
            pass
        async def handle_async_request(self, request):
            if b"pierwsza" in request.content:
                peer_entered.set()
                try:
                    await asyncio.sleep(10)
                finally:
                    peer_cancelled.set()
                pytest.fail("peer request was not cancelled")
            payload = envelope()
            payload["usageMetadata"] = {"promptTokenCount": 11, "candidatesTokenCount": 4,
                                        "thoughtsTokenCount": 5, "totalTokenCount": 15}
            return httpx.Response(200, stream=Chunks([json.dumps(payload).encode()]))
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Network)
    auth = {"Authorization": f"Bearer {paid.create_token(max_calls=2).token}"}
    with paid_client(paid, paid.authorize_paid_start(billing_attested=True)) as client:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first = executor.submit(client.post, "/v1/chat", headers=auth, json={"message": "Pytanie pierwsza"})
            assert peer_entered.wait(5)
            response = client.post("/v1/chat", headers=auth, json=json.loads(QUESTION))
            assert response.status_code == 502 and first.result(timeout=3).status_code == 503
    assert peer_cancelled.is_set()
    summary = paid.accounting_summary()
    assert summary["stopped"] and summary["paid_reserved_microusd"] == 1_000_000


def test_transition_preserves_durable_stop_and_denies_authorization(legacy, paid_settings):
    ledger, _ = legacy
    ledger.stop_for_bound_violation()
    ledger.transition_to_paid(expected_calls=1, expected_units=50_000)
    paid = Storage(paid_settings)
    assert paid.accounting_summary()["stopped"]
    assert sql(paid, "SELECT stopped FROM budget") == [(1,)]
    assert paid.path.with_suffix(".db.billing-stop").is_file()
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        paid.authorize_paid_start(billing_attested=True)


def test_paid_reconciliation_rejects_missing_money_reservation(paid):
    paid.start_paid_worker(paid.authorize_paid_start(billing_attested=True))
    try:
        token = paid.create_token(max_calls=1).token
        paid.prepare_chat(token, str(uuid4()), QUESTION)
    finally:
        paid.finish_paid_worker()
    sql(paid, "DELETE FROM paid_attempts")
    with pytest.raises(ControlError, match="service_unavailable"):
        Storage(paid.settings)


def test_launcher_uses_one_worker_and_ignores_forwarding(paid_settings, tmp_path, monkeypatch):
    from uvicorn import Server

    nonce_file = tmp_path / "nonce"
    nonce_file.write_text("test-nonce\n")
    nonce_file.chmod(0o600)
    recorded = []
    def no_network(server):
        recorded.append(server.config)
        server.started = True
    monkeypatch.setattr("candidate_agent.ops.load_settings", lambda: paid_settings)
    monkeypatch.setattr(Server, "run", no_network)
    assert main(["serve-paid", "--authorization-file", str(nonce_file)]) == 0
    config, = recorded
    assert (config.workers, config.proxy_headers, config.access_log, config.lifespan) == (1, False, False, "on")


@pytest.fixture
def historical_paid(paid):
    token = paid.create_token(max_calls=4).token
    paid.start_paid_worker(paid.authorize_paid_start(billing_attested=True))
    try:
        for _ in range(4):
            prepared = paid.prepare_chat(token, str(uuid4()), QUESTION)
            paid.finalize(prepared.reservation, outcome="provider_error", known_estimate_microusd=123)
    finally:
        paid.finish_paid_worker()
    paid.create_token(max_calls=4)
    return paid


def migrate_evaluation(paid):
    ledger_id = paid.accounting_summary()["ledger_id"]
    paid.transition_to_evaluation(expected_ledger_id=ledger_id, expected_calls=5, expected_paid_calls=4)
    return Storage(paid.settings.model_copy(update={
        "gemini_release": "paid_candidate_evaluation", "fixed_cost_microusd": 20_000,
        "default_token_calls": 100,
    }))


@pytest.fixture
def evaluation(historical_paid):
    return migrate_evaluation(historical_paid)


def test_evaluation_transition_preserves_history_and_invalidates_old_startup(historical_paid, monkeypatch):
    paid = historical_paid
    before = paid.accounting_summary()
    tables = ("budget", "attempts", "paid_attempts", "credentials", "paid_credentials", "question_audit")
    history = {table: sql(paid, f"SELECT * FROM {table}") for table in tables}
    old_nonce = paid.authorize_paid_start(billing_attested=True)
    monkeypatch.setattr("candidate_agent.ops.load_settings", lambda: paid.settings)
    args = ["transition-evaluation", "--expected-ledger-id", before["ledger_id"],
            "--expected-calls", "5", "--expected-paid-calls", "4"]
    assert main(args) == 0
    evaluation = Storage(paid.settings.model_copy(update={
        "gemini_release": "paid_candidate_evaluation", "fixed_cost_microusd": 20_000,
    }))
    assert {table: sql(paid, f"SELECT * FROM {table}") for table in tables} == history
    summary = evaluation.accounting_summary()
    assert summary["ledger_id"] == before["ledger_id"]
    assert summary["lifetime_attempts"] == 5
    assert (summary["synthetic_attempts"], summary["synthetic_units"]) == (1, 50_000)
    assert (summary["historical_paid_attempts"], summary["historical_paid_reserved_microusd"]) == (4, 2_000_000)
    assert (summary["evaluation_attempts"], summary["evaluation_reserved_microusd"]) == (0, 0)
    assert sql(paid, "SELECT startup_digest, startup_expires_ms FROM paid_release") == [(None, None)]
    with pytest.raises(ControlError, match="paid_startup_blocked"):
        evaluation.start_paid_worker(old_nonce)
    assert main(args) == 1
    assert evaluation.accounting_summary() == summary


@pytest.mark.parametrize(("blocker", "code"), [
    ("active", "paid_startup_blocked"),
    ("pending", "pending_evaluation_history"),
    ("audit_pending", "pending_evaluation_history"),
    ("audit_missing", "inconsistent_evaluation_audit"),
    ("inconsistent", "service_unavailable"),
    ("sqlite_stop", "paid_startup_blocked"),
    ("marker_stop", "paid_startup_blocked"),
    ("wrong_ledger", "unexpected_ledger_totals"),
])
def test_evaluation_transition_fails_closed(historical_paid, blocker, code):
    paid = historical_paid
    ledger_id = paid.accounting_summary()["ledger_id"]
    calls = 5
    paid_calls = 4
    if blocker in ("active", "pending"):
        paid.start_paid_worker(paid.authorize_paid_start(billing_attested=True))
    try:
        if blocker == "pending":
            paid.prepare_chat(paid.create_token(max_calls=1).token, str(uuid4()), QUESTION)
            paid.finish_paid_worker()
            calls, paid_calls = 6, 5
        elif blocker == "audit_pending":
            sql(paid, "UPDATE question_audit SET status='pending'")
        elif blocker == "audit_missing":
            sql(paid, "DELETE FROM question_audit")
        elif blocker == "inconsistent":
            sql(paid, "UPDATE budget SET calls_used=4")
        elif blocker == "sqlite_stop":
            sql(paid, "UPDATE budget SET stopped=1")
        elif blocker == "marker_stop":
            paid._persist_stop_marker()
        elif blocker == "wrong_ledger":
            ledger_id = str(uuid4())
        with pytest.raises(ControlError, match=code):
            paid.transition_to_evaluation(expected_ledger_id=ledger_id, expected_calls=calls,
                                          expected_paid_calls=paid_calls)
        assert sql(paid, "SELECT name FROM sqlite_schema WHERE name='evaluation_attempts'") == []
    finally:
        if blocker == "active":
            paid.finish_paid_worker()


def test_evaluation_transition_rolls_back_ddl_on_failure(historical_paid, monkeypatch):
    paid = historical_paid
    before = paid.accounting_summary()
    apply_schema = paid._apply_schema

    def interrupt(db, resource):
        apply_schema(db, resource)
        raise RuntimeError("interrupted migration")

    monkeypatch.setattr(paid, "_apply_schema", interrupt)
    with pytest.raises(RuntimeError, match="interrupted migration"):
        paid.transition_to_evaluation(expected_ledger_id=before["ledger_id"], expected_calls=5,
                                      expected_paid_calls=4)
    assert Storage(paid.settings).accounting_summary() == before


def test_evaluation_ceiling_and_failed_final_attempt(evaluation, historical_paid, monkeypatch):
    provider_calls = []
    class Network(httpx.AsyncBaseTransport):
        def __init__(self, **kwargs):
            pass

        async def handle_async_request(self, request):
            provider_calls.append(request)
            assert evaluation.accounting_summary()["evaluation_reserved_microusd"] == 2_000_000
            return httpx.Response(200, stream=Chunks([json.dumps(envelope(text="invalid JSON")).encode()]))

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Network)
    issued = evaluation.create_token()
    assert issued.credential.max_queries == 100
    assert issued.credential.expires_at_ms - issued.credential.activated_at_ms == 7 * 86_400_000
    with pytest.raises(ControlError, match="invalid_token_options"):
        evaluation.create_token(max_calls=101)
    others = [evaluation.create_token(max_calls=2) for _ in range(2)]
    with paid_client(evaluation, evaluation.authorize_paid_start(billing_attested=True)) as client:
        storage = client.app.state.storage
        now = [storage.clock()]
        storage.clock = lambda: now[0]
        access = client.get("/v1/access", headers={"Authorization": f"Bearer {issued.token}"})
        assert access.json()["remaining_queries"] == 100
        for index in range(99):
            now[0] += 60_000
            prepared = storage.prepare_chat(issued.token, str(uuid4()), QUESTION)
            assert prepared.reservation.reserved_microusd == 20_000
            storage.finalize(prepared.reservation, outcome=("timeout", "cancelled")[index % 2])

        entrants = Barrier(2)
        def chat(credential):
            entrants.wait(timeout=5)
            return client.post("/v1/chat", headers={"Authorization": f"Bearer {credential.token}"},
                               json=json.loads(QUESTION))

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(chat, others))
        assert sorted(response.status_code for response in responses) == [429, 502]
        rejected = next(response for response in responses if response.status_code == 429)
        assert rejected.json()["error"]["code"] == "global_call_limit"
        assert len(provider_calls) == 1

    summary = Storage(evaluation.settings).accounting_summary()
    assert (summary["evaluation_attempts"], summary["evaluation_reserved_microusd"]) == (100, 2_000_000)
    assert (summary["lifetime_attempts"], summary["paid_reserved_microusd"]) == (105, 4_000_000)
    assert sql(evaluation, "SELECT count(DISTINCT reserved_microusd), min(reserved_microusd) "
               "FROM attempts JOIN evaluation_attempts ON id=attempt_id") == [(1, 20_000)]
    with pytest.raises(ControlError, match="service_unavailable"):
        historical_paid.transition_to_evaluation(expected_ledger_id=summary["ledger_id"], expected_calls=5,
                                                 expected_paid_calls=4)
    assert evaluation.accounting_summary() == summary


def test_evaluation_billing_anomaly_keeps_reservation_and_stops(evaluation, monkeypatch):
    class Network(httpx.AsyncBaseTransport):
        def __init__(self, **kwargs):
            pass

        async def handle_async_request(self, request):
            result = envelope()
            result["usageMetadata"] = {"promptTokenCount": 16_385, "totalTokenCount": 16_385}
            return httpx.Response(200, stream=Chunks([json.dumps(result).encode()]))

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Network)
    token = evaluation.create_token().token
    with paid_client(evaluation, evaluation.authorize_paid_start(billing_attested=True)) as client:
        assert client.post("/v1/chat", headers={"Authorization": f"Bearer {token}"},
                           json=json.loads(QUESTION)).status_code == 503
    summary = evaluation.accounting_summary()
    assert summary["stopped"] and summary["evaluation_reserved_microusd"] == 20_000
    assert sql(evaluation, "SELECT stopped FROM budget") == [(1,)]
    assert evaluation.path.with_suffix(".db.billing-stop").exists()
    assert agent.estimate_microusd(evaluation.settings.max_billable_input_tokens,
                                  evaluation.settings.max_billable_output_tokens) == 5_596
