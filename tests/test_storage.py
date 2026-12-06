import asyncio
import hashlib
import json
import os
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from uuid import uuid4

import pytest

from candidate_agent.agent import FakeProvider
from candidate_agent.config import Settings
from candidate_agent.security import ControlError
from candidate_agent.storage import DAY_MS, Storage, ValidatedAnswer

NOW = 1_800_000_000_000
QUESTION = b'{"message":"Czy kandydat zna Pythona?"}'


@pytest.fixture
def ledger(tmp_path):
    return make_ledger(tmp_path)


def make_ledger(tmp_path, *, max_calls=100, max_cost=5_000_000, cost=50_000, retention_days=7):
    now = [NOW]
    settings = Settings(database_path=tmp_path / "ledger.db", environment="test",
                        global_max_calls=max_calls, global_max_cost_microusd=max_cost,
                        default_token_calls=min(50, max_calls), fixed_cost_microusd=cost,
                        audit_retention_days=retention_days)
    Storage.initialize(settings)
    return Storage(settings, clock=lambda: now[0]), now


def sql(storage, query, parameters=()):
    with closing(sqlite3.connect(storage.path)) as db, db:
        return db.execute(query, parameters).fetchall()


def reserve(storage, token, request_id=None):
    # Isolate the ledger transaction in accounting tests. Exercise the
    # supported admission path separately with prepare_chat.
    return storage._reserve(token, request_id or str(uuid4()), "Czy kandydat zna Pythona?", False)


def usage(storage):
    return sql(storage, "SELECT calls_used, committed_microusd FROM budget")[0]


def race(count, operation):
    barrier = Barrier(count)

    def contender(_):
        barrier.wait()
        try:
            operation()
            return "accepted"
        except ControlError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(contender, range(count)))


def test_credentials_and_replacement(ledger):
    storage, now = ledger
    issued = storage.create_token()
    credential = issued.credential
    assert credential.expires_at_ms == NOW + 7 * DAY_MS
    assert credential.max_queries == 50
    assert storage.path.stat().st_mode & 0o777 == 0o600
    assert sql(storage, "SELECT token_hash FROM credentials") == [
        (hashlib.sha256(issued.token.encode()).hexdigest(),)]
    assert issued.token.encode() not in storage.path.read_bytes()
    assert issued.token not in repr(issued)
    assert storage.list_tokens() == [credential]
    for instant, code in [(NOW - 1, "invalid_credential"),
                          (NOW + 7 * DAY_MS, "credential_expired")]:
        now[0] = instant
        with pytest.raises(ControlError, match=code):
            storage.authenticate(issued.token)
    for instant in [NOW, NOW + 7 * DAY_MS - 1]:
        now[0] = instant
        assert storage.authenticate(issued.token) == credential
    now[0] = NOW
    reserve(storage, issued.token)
    storage.admit(issued.token, "chat")
    storage.revoke_token(credential.id)
    with pytest.raises(ControlError, match="invalid_credential"):
        reserve(storage, issued.token)
    replacement = storage.create_token()
    assert replacement.credential.id != credential.id
    assert replacement.token != issued.token
    assert usage(storage) == (1, 50_000)


@pytest.mark.parametrize("token", ["", "bad", "A" * 43])
def test_invalid_credentials_do_not_enter_rate_gate(ledger, token):
    storage, _ = ledger
    with pytest.raises(ControlError, match="invalid_credential"):
        storage.admit(token, "chat")
    assert sql(storage, "SELECT * FROM rate_events") == []


def test_independent_rolling_buckets_and_exact_boundary(ledger):
    storage, now = ledger
    token = storage.create_token().token
    for _ in range(5):
        storage.admit(token, "chat")
        storage.admit(token, "access")
    now[0] += 1501
    for bucket in ("chat", "access"):
        with pytest.raises(ControlError, match="rate_limited") as error:
            storage.admit(token, bucket)
        assert error.value.retry_after == 59
    now[0] = NOW + 59_999
    with pytest.raises(ControlError) as error:
        storage.admit(token, "chat")
    assert error.value.retry_after == 1
    now[0] += 1
    storage.admit(token, "chat")
    assert sql(storage, "SELECT bucket, admitted_at_ms FROM rate_events") == [
        ("chat", NOW + 60_000)]


def test_concurrent_rate_admission(ledger):
    storage, _ = ledger
    token = storage.create_token().token
    assert sorted(race(10, lambda: storage.admit(token, "chat"))) == (
        ["accepted"] * 5 + ["rate_limited"] * 5)


@pytest.mark.parametrize(
    "cap, limit, max_cost, denied",
    [(100, 1, 5_000_000, "credential_quota_exhausted"),
     (1, 1, 5_000_000, "global_call_limit"),
     (100, 50, 50_000, "cost_limit")],
)
def test_concurrent_last_slot(tmp_path, cap, limit, max_cost, denied):
    storage, _ = make_ledger(tmp_path, max_calls=cap, max_cost=max_cost)
    token = storage.create_token(max_calls=limit).token
    other = storage.create_token(max_calls=limit).token
    if denied == "global_call_limit":
        tokens = iter([token, other])
        operation = lambda: reserve(storage, next(tokens))
    else:
        operation = lambda: reserve(storage, token)
    assert sorted(race(2, operation)) == ["accepted", denied]
    assert usage(storage) == (1, 50_000)
    assert sql(storage, "SELECT count(*) FROM question_audit") == [(1,)]


def test_full_approved_call_and_lifetime_caps(tmp_path):
    storage, _ = make_ledger(tmp_path, cost=1)
    first = storage.create_token()
    for _ in range(50):
        reserve(storage, first.token)
    with pytest.raises(ControlError, match="credential_quota_exhausted"):
        reserve(storage, first.token)
    second = storage.create_token()
    for _ in range(50):
        reserve(storage, second.token)
    with pytest.raises(ControlError, match="global_call_limit"):
        reserve(storage, storage.create_token().token)
    assert usage(storage) == (100, 100)


def test_full_approved_cost_cap(tmp_path):
    storage, _ = make_ledger(tmp_path, cost=500_000)
    token = storage.create_token().token
    for _ in range(10):
        reserve(storage, token)
    with pytest.raises(ControlError, match="cost_limit"):
        reserve(storage, token)
    assert usage(storage) == (10, 5_000_000)


def test_duplicate_request_then_transcript_purge(ledger):
    storage, now = ledger
    token = storage.create_token().token
    pending = reserve(storage, token)
    with pytest.raises(ControlError, match="service_unavailable"):
        storage.prepare_chat(token, pending.request_id, QUESTION)
    assert sql(storage, "SELECT count(*) FROM question_audit") == [(1,)]
    now[0] += 7 * DAY_MS
    assert storage.purge_audit(NOW) == 1
    assert usage(storage) == (1, 50_000)
    assert sql(storage, "SELECT request_id FROM attempts") == [(pending.request_id,)]


def test_reservation_rollback_and_zero_provider_calls(ledger):
    storage, _ = ledger
    token = storage.create_token().token
    sql(storage, "CREATE TRIGGER reject_audit BEFORE INSERT ON question_audit "
                 "BEGIN SELECT RAISE(ABORT, 'synthetic exception details'); END")
    fake = FakeProvider()
    with pytest.raises(ControlError, match="^service_unavailable$"):
        prepared = storage.prepare_chat(token, str(uuid4()), QUESTION)
        asyncio.run(fake.generate(prepared.question))
    assert fake.calls == 0
    assert usage(storage) == (0, 0)
    assert storage.authenticate(token).queries_used == 0
    assert sql(storage, "SELECT * FROM attempts") == []
    assert sql(storage, "SELECT * FROM question_audit") == []


@pytest.mark.parametrize("outcome", ["success", "timeout", "provider_error",
                                    "invalid_output", "cancelled"])
def test_finalization_and_restart_preserve_reservation(ledger, outcome):
    storage, now = ledger
    issued = storage.create_token()
    request_id = str(uuid4())
    prepared = storage.prepare_chat(issued.token, request_id, QUESTION)
    pending = prepared.reservation
    assert sql(storage, "SELECT request_id, credential_id, status FROM question_audit") == [
        (request_id, issued.credential.id, "pending")]
    restart = Storage(storage.settings, clock=lambda: now[0])
    assert usage(restart) == (1, 50_000)
    assert sql(restart, "SELECT id, request_id, credential_id, outcome FROM attempts") == [
        (pending.id, request_id, issued.credential.id, "pending")]
    fake = FakeProvider()
    asyncio.run(fake.generate(prepared.question))
    assert fake.calls == 1
    answer = ValidatedAnswer("answered", "Fikcyjna odpowiedź", ("EXP-001",)) if outcome == "success" else None
    now[0] += 10
    assert restart.finalize(pending, outcome=outcome, answer=answer, elapsed_ms=10)
    assert not restart.finalize(pending, outcome="provider_error")
    assert usage(restart) == (1, 50_000)
    assert restart.authenticate(issued.token).queries_used == 1
    status, evidence, error, stored, completed = sql(
        restart, "SELECT status, evidence_ids_json, error_code, answer, completed_at_ms "
                 "FROM question_audit")[0]
    assert completed == NOW + 10
    if answer:
        assert (status, json.loads(evidence), error, stored) == (
            "answered", ["EXP-001"], None, answer.answer)
    else:
        assert status == "error" and error and evidence is None and stored is None


def test_finalization_failure_retains_consumed_pending_attempt(ledger):
    storage, _ = ledger
    pending = reserve(storage, storage.create_token().token)
    sql(storage, "CREATE TRIGGER reject_update BEFORE UPDATE ON question_audit "
                 "BEGIN SELECT RAISE(ABORT, 'synthetic exception details'); END")
    with pytest.raises(ControlError, match="^service_unavailable$"):
        storage.finalize(pending, outcome="success", answer=ValidatedAnswer("unknown", "Synthetic"))
    assert sql(storage, "SELECT status FROM question_audit") == [("pending",)]
    assert sql(storage, "SELECT outcome FROM attempts") == [("pending",)]
    assert usage(storage) == (1, 50_000)


def test_persistent_stop_even_when_audit_finalization_fails(ledger):
    storage, now = ledger
    token = storage.create_token().token
    pending = reserve(storage, token)
    sql(storage, "DELETE FROM question_audit")
    with pytest.raises(ControlError, match="service_unavailable"):
        storage.finalize(pending, outcome="bound_violation")
    restarted = Storage(storage.settings, clock=lambda: now[0])
    with pytest.raises(ControlError, match="service_unavailable"):
        reserve(restarted, token)
    assert usage(restarted) == (1, 50_000)
    assert sql(restarted, "SELECT stopped FROM budget") == [(1,)]


@pytest.mark.parametrize("failure", ["missing", "corrupt", "inconsistent",
                                    "credential_counter", "schema", "lock"])
def test_bad_persistent_state_fails_closed(ledger, failure):
    storage, _ = ledger
    token = storage.create_token().token
    with closing(sqlite3.connect(storage.path, isolation_level=None)) as locker:
        if failure in ("missing", "corrupt"):
            storage.path.unlink()
            if failure == "corrupt":
                storage.path.write_bytes(b"synthetic corrupt data")
        elif failure == "inconsistent":
            sql(storage, "UPDATE budget SET calls_used=1")
        elif failure == "credential_counter":
            sql(storage, "UPDATE credentials SET queries_used=1")
        elif failure == "schema":
            sql(storage, "DROP INDEX audit_expiry")
        else:
            locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(ControlError, match="service_unavailable"):
            Storage(storage.settings, busy_timeout_ms=10)
    if failure == "missing":
        assert not storage.path.exists()
    if failure in ("inconsistent", "credential_counter"):
        with pytest.raises(ControlError, match="service_unavailable"):
            reserve(storage, token)


def test_audit_deadline_never_extends_and_purge_preserves_ledger(ledger):
    storage, now = ledger
    token = storage.create_token().token
    reserve(storage, token)
    with pytest.raises(ControlError, match="future_evaluation_closure"):
        storage.purge_audit(NOW + 1)
    assert storage.purge_audit(NOW) == 0
    now[0] += 1000
    assert storage.purge_audit(now[0]) == 0
    assert sql(storage, "SELECT purge_after_ms FROM question_audit") == [(NOW + 7 * DAY_MS,)]
    now[0] = NOW + 7 * DAY_MS
    assert storage.purge_audit(NOW + 1000) == 1
    assert usage(storage) == (1, 50_000)
    assert len(storage.list_tokens()) == 1
    assert sql(storage, "SELECT count(*) FROM attempts") == [(1,)]


def test_scope_denied_without_rate_event(ledger):
    storage, _ = ledger
    token = storage.create_token().token
    with closing(sqlite3.connect(storage.path)) as db, db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute("UPDATE credentials SET scope='unsupported'")
    with pytest.raises(ControlError, match="insufficient_scope"):
        storage.admit(token, "chat")
    assert sql(storage, "SELECT * FROM rate_events") == []


def test_failed_stop_write_blocks_other_instances_and_restart(ledger, monkeypatch):
    storage, _ = ledger
    token = storage.create_token().token
    reserve(storage, token)
    peer = Storage(storage.settings, clock=lambda: NOW, busy_timeout_ms=10)
    with closing(sqlite3.connect(storage.path, isolation_level=None)) as locker:
        locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(ControlError, match="service_unavailable"):
            peer.stop_for_bound_violation()
    assert sql(storage, "SELECT stopped FROM budget") == [(0,)]
    with pytest.raises(ControlError, match="service_unavailable"):
        storage.prepare_chat(token, str(uuid4()), QUESTION)

    # Discard process-local state to exercise the durable restart gate.
    monkeypatch.setattr("candidate_agent.storage._billing_stops", set())
    restarted = Storage(storage.settings, clock=lambda: NOW)
    with pytest.raises(ControlError, match="service_unavailable"):
        restarted.prepare_chat(token, str(uuid4()), QUESTION)
    restarted.stop_for_bound_violation()
    assert sql(storage, "SELECT stopped FROM budget") == [(1,)]
    assert usage(storage) == (1, 50_000)


def test_dual_stop_write_failure_latches_process(ledger, monkeypatch):
    storage, _ = ledger
    issued = storage.create_token()

    def fail_marker():
        raise OSError("synthetic filesystem failure")

    monkeypatch.setattr(storage, "_persist_stop_marker", fail_marker)
    monkeypatch.setattr(storage, "busy_timeout_ms", 10)
    with closing(sqlite3.connect(storage.path, isolation_level=None)) as locker:
        locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(ControlError, match="service_unavailable"):
            storage.stop_for_bound_violation()
    peer = Storage(storage.settings, clock=lambda: NOW)
    with pytest.raises(ControlError, match="service_unavailable"):
        peer.prepare_chat(issued.token, str(uuid4()), QUESTION)
    assert usage(storage) == (0, 0)
    peer.stop_for_bound_violation()
    assert sql(storage, "SELECT stopped FROM budget") == [(1,)]


def test_closure_survives_cleanup_failure_and_empty_audit(tmp_path):
    storage, now = make_ledger(tmp_path, retention_days=1)
    issued = storage.create_token()
    reserve(storage, issued.token)
    now[0] += DAY_MS
    sql(storage, "CREATE TRIGGER reject_purge BEFORE DELETE ON question_audit "
                 "BEGIN SELECT RAISE(ABORT, 'synthetic deletion failure'); END")
    with pytest.raises(ControlError, match="service_unavailable"):
        storage.purge_audit(NOW)
    sql(storage, "DROP TRIGGER reject_purge")
    peer = Storage(storage.settings, clock=lambda: now[0])
    for bucket in ("chat", "access"):
        with pytest.raises(ControlError, match="invalid_credential"):
            peer.admit(issued.token, bucket)
    assert peer.purge_audit(NOW + 1000) == 1
    assert peer.purge_audit(now[0]) == 0
    assert sql(peer, "SELECT evaluation_closed_at_ms, audit_purge_after_ms FROM budget") == [
        (NOW, NOW + DAY_MS)]
    with pytest.raises(ControlError, match="evaluation_closed"):
        peer.create_token()
    assert usage(peer) == (1, 50_000)


@pytest.mark.parametrize("change", ["closure", "revocation"])
def test_credential_rechecked_between_admission_and_reservation(ledger, monkeypatch, change):
    storage, _ = ledger
    issued = storage.create_token()
    original_admit = storage.admit

    def admit_then_invalidate(*args, **kwargs):
        credential = original_admit(*args, **kwargs)
        if change == "closure":
            storage.purge_audit(NOW)
        else:
            storage.revoke_token(credential.id)
        return credential

    monkeypatch.setattr(storage, "admit", admit_then_invalidate)
    with pytest.raises(ControlError, match="invalid_credential"):
        storage.prepare_chat(issued.token, str(uuid4()), QUESTION)
    assert sql(storage, "SELECT * FROM question_audit") == []
    assert usage(storage) == (0, 0)


def test_stopped_ledger_cannot_be_reinitialized_with_marker(ledger, monkeypatch):
    storage, _ = ledger
    storage.stop_for_bound_violation()
    storage.path.unlink()
    monkeypatch.setattr("candidate_agent.storage._billing_stops", set())
    with pytest.raises(ControlError, match="billing_stopped"):
        Storage.initialize(storage.settings)
    assert not storage.path.exists()


def test_marker_retry_syncs_existing_file_after_failed_fsync(ledger, monkeypatch):
    storage, _ = ledger
    real_fsync = os.fsync
    synced = []

    def fail_first_fsync(fd):
        synced.append(stat.S_ISREG(os.fstat(fd).st_mode))
        if len(synced) == 1:
            raise OSError("synthetic fsync failure")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_first_fsync)
    with pytest.raises(OSError):
        storage._persist_stop_marker()
    storage._persist_stop_marker()
    assert synced == [True, True, False]


def test_unsupported_sqlite_refuses_before_creating_database(tmp_path, monkeypatch):
    settings = Settings(database_path=tmp_path / "ledger.db", fixed_cost_microusd=1)
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 36, 0))
    with pytest.raises(ControlError, match="unsupported_sqlite_version"):
        Storage.initialize(settings)
    assert not settings.database_path.exists()
    with pytest.raises(ControlError, match="unsupported_sqlite_version"):
        Storage(settings)
