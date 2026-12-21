"""Transactional SQLite credentials, permanent reservations and protected audit."""
import asyncio
import fcntl
import hmac
import json
import os
import sqlite3
import stat
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, closing
from contextvars import ContextVar
from dataclasses import dataclass, field
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
from threading import Event, Lock
from time import monotonic, monotonic_ns, time_ns
from typing import Literal, TypeVar
from uuid import UUID, uuid4

from .config import (
    DEMO_QUESTION, DEMO_RESERVATION_UNITS, PAID_BUDGET_MICROUSD,
    EVALUATION_BUDGET_MICROUSD, EVALUATION_MAX_ATTEMPTS, EVALUATION_RESERVATION_MICROUSD,
    PAID_MAX_ATTEMPTS, PAID_RESERVATION_MICROUSD, Settings, revalidate_settings,
)
from .models import PrivacyRefusal
from .observability import emit_control_event
from .security import (
    ControlError, generate_token, sanitize_audit, screen_question, token_digest,
    valid_token_format, validate_question,
)

DAY_MS = 86_400_000
WINDOW_MS = 60_000
MIN_SQLITE_VERSION = (3, 37, 0)
MAX_BILLING_STOP_JOBS = 100
BILLING_STOP_BUDGET_SECONDS = 2
DATABASE_SHUTDOWN_GRACE_SECONDS = 2
_billing_stop_lock = Lock()
_billing_stops: set[Path] = set()
BUCKET = Literal["chat", "access"]
ANSWER_STATUSES = {"answered", "partially_answered", "unknown", "out_of_scope"}
ATTEMPT_ERRORS = {
    "timeout": "request_timeout",
    "provider_error": "service_unavailable",
    "invalid_output": "invalid_provider_response",
    "cancelled": "service_unavailable",
    "audit_error": "service_unavailable",
    "bound_violation": "service_unavailable",
}


_WorkResult = TypeVar("_WorkResult")
_database_budget: ContextVar[tuple[float, Event] | None] = ContextVar("database_budget", default=None)


def _remaining_database_time() -> float:
    budget = _database_budget.get()
    if budget is None:
        return float("inf")
    deadline, abandoned = budget
    if abandoned.is_set() or (remaining := deadline - monotonic()) <= 0:
        raise ControlError("request_timeout")
    return remaining


class DatabaseWorker:
    """Bound active and waiting database jobs on one application event loop.

    Capacity belongs to the underlying task until its worker thread returns,
    even if the request times out or is disconnected.
    """

    def __init__(self, *, paid: bool = False) -> None:
        self._normal_slot = asyncio.Semaphore(4)
        self._billing_slot = asyncio.Semaphore(1)
        self._billing_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="billing-stop")
        self._normal_jobs = 0
        self._tasks: set[asyncio.Task] = set()
        self._billing_stops: dict[asyncio.Task, Reservation] = {}
        self._paid = paid
        self._paid_stop: asyncio.Task | None = None
        self._marker_work: asyncio.Future | None = None
        self._closed = False

    async def run(
        self, deadline: float, operation: Callable[..., _WorkResult], *args,
        finish_if_abandoned: bool = False, **kwargs,
    ) -> _WorkResult:
        if self._closed or self._normal_jobs >= 8:
            raise ControlError("service_unavailable")
        self._normal_jobs += 1
        abandoned = Event()
        worker = None
        slot = self._normal_slot

        def execute() -> _WorkResult:
            budget = _database_budget.set((deadline, abandoned))
            try:
                _remaining_database_time()
                return operation(*args, **kwargs)
            finally:
                _database_budget.reset(budget)

        def release(task: asyncio.Task) -> None:
            self._tasks.discard(task)
            self._normal_jobs -= 1
            slot.release()
            if not task.cancelled():
                task.exception()

        try:
            async with asyncio.timeout(max(0, deadline - monotonic())):
                await slot.acquire()
                if self._closed or monotonic() >= deadline:
                    slot.release()
                    raise ControlError("service_unavailable" if self._closed else "request_timeout")
                worker = asyncio.create_task(asyncio.to_thread(execute))
                self._tasks.add(worker)
                worker.add_done_callback(release)
                return await asyncio.shield(worker)
        except TimeoutError:
            raise ControlError("request_timeout") from None
        finally:
            if worker is None:
                self._normal_jobs -= 1
            elif not finish_if_abandoned:
                abandoned.set()

    def submit_billing_stop(
        self, reservation: "Reservation", operation: Callable[..., bool], **kwargs,
    ) -> asyncio.Task[bool]:
        """Accept durable stop work independently of the HTTP waiter.

        The single billing lane retains at most one job per possible reserved
        attempt. A fresh SQLite budget starts inside the worker thread.
        """
        submitted_at = monotonic_ns()
        dispatched = False

        def report(outcome: str) -> None:
            emit_control_event(
                "billing_stop_work", started_ns=submitted_at, outcome=outcome,
                request_id=reservation.request_id, credential_id=reservation.credential_id,
                attempt_id=reservation.id,
            )

        if self._closed or len(self._billing_stops) >= MAX_BILLING_STOP_JOBS:
            report("not_accepted")
            raise ControlError("service_unavailable")

        def execute() -> bool:
            budget = _database_budget.set((monotonic() + BILLING_STOP_BUDGET_SECONDS, Event()))
            try:
                return operation(reservation, **kwargs)
            finally:
                _database_budget.reset(budget)

        async def persist() -> bool:
            nonlocal dispatched
            async with self._billing_slot:
                dispatched = True
                return await asyncio.get_running_loop().run_in_executor(self._billing_executor, execute)

        def completed(task: asyncio.Task) -> None:
            self._billing_stops.pop(task)
            if self._closed and not self._billing_stops:
                self._billing_executor.shutdown(wait=False)
            if task.cancelled():
                report("completion_unconfirmed" if dispatched else "not_executed")
            elif task.exception() is not None:
                report("failed")

        task = asyncio.create_task(persist())
        self._billing_stops[task] = reservation
        task.add_done_callback(completed)
        return task

    def stop_paid_dispatch(self, storage: "Storage", reservation: "Reservation") -> asyncio.Task:
        """Run independent stop writes within a process-level deadline."""
        if self._paid_stop is not None:
            return self._paid_stop
        try:
            sqlite_work = self.submit_billing_stop(reservation, storage._persist_sqlite_stop)
            marker_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="billing-marker")
            try:
                marker_work = asyncio.get_running_loop().run_in_executor(marker_executor, storage._persist_stop_marker)
            finally:
                marker_executor.shutdown(wait=False)
        except Exception:
            self._terminate_paid("stop_submission_failed", reservation)
            raise
        self._marker_work = marker_work
        # A marker that finishes after the watchdog must still have its exception retrieved.
        marker_work.add_done_callback(lambda future: None if future.cancelled() else future.exception())

        async def supervise() -> None:
            done, _ = await asyncio.wait(
                (sqlite_work, marker_work), timeout=BILLING_STOP_BUDGET_SECONDS,
            )
            if not any(not job.cancelled() and job.exception() is None for job in done):
                self._terminate_paid("durable_stop_unconfirmed", reservation)
                raise ControlError("service_unavailable")
            emit_control_event(
                "billing_stop", started_ns=monotonic_ns(), outcome="durable_stop_confirmed",
                request_id=reservation.request_id, credential_id=reservation.credential_id, attempt_id=reservation.id,
            )

        self._paid_stop = asyncio.create_task(supervise())
        self._paid_stop.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        return self._paid_stop

    @staticmethod
    def _terminate_paid(reason: str, reservation: "Reservation | None" = None) -> None:
        try:
            emit_control_event(
                "paid_worker_termination", started_ns=monotonic_ns(), outcome=reason,
                request_id=reservation.request_id if reservation else None,
                credential_id=reservation.credential_id if reservation else None,
                attempt_id=reservation.id if reservation else None,
            )
        finally:
            os._exit(70)

    async def close(self) -> None:
        self._closed = True
        if not self._billing_stops:
            self._billing_executor.shutdown(wait=False)
        started = monotonic_ns()
        tasks = self._tasks | self._billing_stops.keys()
        if self._paid_stop is not None:
            tasks.add(self._paid_stop)
        if self._marker_work is not None:
            tasks.add(self._marker_work)
        if not tasks:
            return
        try:
            grace = DATABASE_SHUTDOWN_GRACE_SECONDS + (BILLING_STOP_BUDGET_SECONDS if self._paid else 0)
            await asyncio.wait(tasks, timeout=grace)
        finally:
            pending = {task for task in tasks if not task.done()}
            normal_pending = len(pending & self._tasks)
            if normal_pending:
                emit_control_event(
                    "database_shutdown", started_ns=started, outcome="unfinished",
                    pending_jobs=normal_pending,
                )
            for task in pending:
                reservation = self._billing_stops.get(task)
                if reservation is not None:
                    emit_control_event(
                        "billing_stop_work", started_ns=started, outcome="shutdown_unfinished",
                        request_id=reservation.request_id, credential_id=reservation.credential_id,
                        attempt_id=reservation.id,
                    )
            if pending and self._paid:
                self._terminate_paid("shutdown_unfinished")
                raise ControlError("service_unavailable")


def utc_now_ms() -> int:
    return time_ns() // 1_000_000


def _schema() -> str:
    return files("candidate_agent").joinpath("schema.sql").read_text(encoding="utf-8")


def _require_sqlite() -> None:
    if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
        raise ControlError("unsupported_sqlite_version")


def _billing_marker(path: Path) -> Path:
    return path.with_name(path.name + ".billing-stop")


def _billing_stop_active(path: Path) -> bool:
    with _billing_stop_lock:
        if path in _billing_stops:
            return True
    return _billing_marker_exists(path)


def _billing_marker_exists(path: Path) -> bool:
    try:
        _billing_marker(path).lstat()
    except FileNotFoundError:
        return False
    return True


def _schema_objects(db: sqlite3.Connection) -> list[tuple]:
    return [tuple(row) for row in db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
    )]


@dataclass(frozen=True)
class Credential:
    id: str
    scope: str
    activated_at_ms: int
    expires_at_ms: int
    revoked_at_ms: int | None
    max_queries: int
    queries_used: int

    @property
    def remaining_queries(self) -> int:
        return self.max_queries - self.queries_used


@dataclass(frozen=True)
class IssuedCredential:
    credential: Credential
    token: str = field(repr=False)


@dataclass(frozen=True)
class Reservation:
    id: str
    request_id: str
    credential_id: str
    reserved_microusd: int


@dataclass(frozen=True)
class PreparedChat:
    question: str = field(repr=False)
    reservation: Reservation


@dataclass(frozen=True)
class ValidatedAnswer:
    """Answer after structure, provenance and output privacy validation."""

    status: Literal["answered", "partially_answered", "unknown", "out_of_scope"]
    answer: str = field(repr=False)
    evidence_ids: tuple[str, ...] = ()


def _credential(row: sqlite3.Row) -> Credential:
    return Credential(row["id"], row["scope"], row["activated_at_ms"],
                      row["expires_at_ms"], row["revoked_at_ms"],
                      row["max_queries"], row["queries_used"])


class Storage:
    """Validate persisted state at construction. Open only existing databases."""

    def __init__(
        self, settings: Settings, *, clock: Callable[[], int] = utc_now_ms,
        busy_timeout_ms: int = 1000,
    ) -> None:
        if not 0 <= busy_timeout_ms <= 1000:
            raise ValueError("Invalid SQLite busy timeout")
        self.settings = settings
        self.path = settings.database_path.resolve()
        self.clock = clock
        self.busy_timeout_ms = busy_timeout_ms
        self._paid_lock_fd: int | None = None
        _require_sqlite()
        with self._transaction("startup") as db:
            self._check_schema(db)
            budget = self._check_accounting(db)
            self.fixed_cost_microusd = (
                settings.paid_policy[1] if settings.paid_release else budget["fixed_cost_microusd"]
            )

    def _check_schema(self, db: sqlite3.Connection) -> None:
        with closing(sqlite3.connect(":memory:")) as expected:
            expected.executescript(_schema())
            if self.settings.paid_release:
                expected.executescript(files("candidate_agent").joinpath("paid.sql").read_text())
            if self.settings.evaluation_release:
                expected.executescript(files("candidate_agent").joinpath("evaluation.sql").read_text())
            schema_matches = _schema_objects(db) == _schema_objects(expected)
        if (not schema_matches or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone() is not None):
            raise sqlite3.DatabaseError

    def transition_to_paid(self, *, expected_calls: int, expected_units: int) -> None:
        """One-way owner operation. The old schema is verified under the same writer lock."""
        if self.settings.paid_release:
            raise ControlError("invalid_transition_mode")
        with self._transaction("transition_paid") as db:
            self._check_schema(db)
            budget = self._check_accounting(db)
            if (budget["calls_used"] != expected_calls or budget["committed_microusd"] != expected_units
                    or budget["max_calls"] != 100 or budget["max_cost_microusd"] != PAID_BUDGET_MICROUSD
                    or budget["fixed_cost_microusd"] != DEMO_RESERVATION_UNITS):
                raise ControlError("unexpected_ledger_totals")
            self._apply_schema(db, "paid.sql")
            db.execute("INSERT INTO paid_release (id, ledger_id) VALUES (1, ?)", (str(uuid4()),))

    @staticmethod
    def _apply_schema(db: sqlite3.Connection, resource: str) -> None:
        # executescript would implicitly commit the active transaction.
        statement = ""
        for line in files("candidate_agent").joinpath(resource).read_text().splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""

    def transition_to_evaluation(self, *, expected_ledger_id: str, expected_calls: int,
                                 expected_paid_calls: int) -> None:
        if not self.settings.paid_release or self.settings.evaluation_release:
            raise ControlError("invalid_transition_mode")
        try:
            with self.path.open("rb") as ledger:
                fcntl.flock(ledger, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self._transaction("transition_evaluation") as db:
                    self._check_schema(db)
                    state = self._startup_state(db)
                    calls = db.execute("SELECT calls_used FROM budget WHERE id=1").fetchone()[0]
                    paid_calls, _ = self._paid_totals(db)
                    if (state["ledger_id"] != expected_ledger_id or calls != expected_calls
                            or paid_calls != expected_paid_calls):
                        raise ControlError("unexpected_ledger_totals")
                    if (db.execute("SELECT 1 FROM attempts WHERE outcome='pending'").fetchone()
                            or db.execute("SELECT 1 FROM question_audit WHERE status='pending'").fetchone()):
                        raise ControlError("pending_evaluation_history")
                    if db.execute(
                        "SELECT 1 FROM attempts a LEFT JOIN question_audit q "
                        "ON q.request_id=a.request_id AND q.credential_id=a.credential_id "
                        "WHERE q.completed_at_ms IS NULL "
                        "OR (a.outcome='success' AND q.status='error') "
                        "OR (a.outcome!='success' AND q.status!='error') LIMIT 1"
                    ).fetchone():
                        raise ControlError("inconsistent_evaluation_audit")
                    self._apply_schema(db, "evaluation.sql")
                    db.execute("UPDATE paid_release SET startup_digest=NULL, startup_expires_ms=NULL WHERE id=1")
        except OSError:
            raise ControlError("paid_startup_blocked") from None

    def _paid_totals(self, db: sqlite3.Connection) -> tuple[int, int]:
        count, reserved, mismatched = db.execute(
            "SELECT count(*), coalesce(sum(p.reserved_microusd), 0), "
            "count(*) FILTER (WHERE a.id IS NULL OR a.reserved_microusd != p.reserved_microusd "
            "OR p.reserved_microusd != ? OR c.credential_id IS NULL) "
            "FROM paid_attempts p LEFT JOIN attempts a ON a.id=p.attempt_id "
            "LEFT JOIN paid_credentials c ON c.credential_id=a.credential_id",
            (PAID_RESERVATION_MICROUSD,),
        ).fetchone()
        if mismatched or count > PAID_MAX_ATTEMPTS or reserved > PAID_BUDGET_MICROUSD:
            raise sqlite3.DatabaseError
        return count, reserved

    def _evaluation_totals(self, db: sqlite3.Connection) -> tuple[int, int]:
        count, reserved, mismatched = db.execute(
            "SELECT count(*), coalesce(sum(a.reserved_microusd), 0), "
            "count(*) FILTER (WHERE a.id IS NULL OR a.reserved_microusd != ? OR c.credential_id IS NULL) "
            "FROM evaluation_attempts e LEFT JOIN attempts a ON a.id=e.attempt_id "
            "LEFT JOIN paid_credentials c ON c.credential_id=a.credential_id",
            (EVALUATION_RESERVATION_MICROUSD,),
        ).fetchone()
        if mismatched or count > EVALUATION_MAX_ATTEMPTS or reserved > EVALUATION_BUDGET_MICROUSD:
            raise sqlite3.DatabaseError
        return count, reserved

    def _startup_digest(self, ledger_id: str, nonce: str) -> str:
        settings = self.settings
        settings.require_paid_release()
        identity = self.path.stat()
        binding = {
            "ledger": ledger_id, "release": settings.model_dump(mode="json"),
            "device": identity.st_dev, "inode": identity.st_ino,
            "paid_policy": settings.paid_policy,
            "rate_limits": settings.rate_limits,
            "max_token_valid_days": settings.max_token_valid_days,
            "provider_key_digest": sha256(settings.provider_api_key.get_secret_value().encode()).hexdigest(),
            "nonce": nonce,
        }
        return sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()

    def _startup_state(self, db: sqlite3.Connection) -> sqlite3.Row:
        self.settings.require_paid_release()
        budget = self._check_accounting(db)
        state = db.execute("SELECT * FROM paid_release WHERE id=1").fetchone()
        if (state["worker_active"] or budget["stopped"] or _billing_stop_active(self.path)
                or budget["evaluation_closed_at_ms"] is not None):
            raise ControlError("paid_startup_blocked")
        return state

    def authorize_paid_start(self, *, billing_attested: bool) -> str:
        if not self.settings.paid_release or billing_attested is not True:
            raise ControlError("paid_attestation_required")
        nonce = generate_token()
        with self._transaction("authorize_paid_start") as db:
            state = self._startup_state(db)
            db.execute("UPDATE paid_release SET startup_digest=?, startup_expires_ms=? WHERE id=1",
                       (self._startup_digest(state["ledger_id"], nonce), self.clock() + 300_000))
        return nonce

    def start_paid_worker(self, nonce: str) -> None:
        if (not self.settings.paid_release or not valid_token_format(nonce)
                or self._paid_lock_fd is not None):
            raise ControlError("paid_startup_blocked")
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self._transaction("start_paid") as db:
                state = self._startup_state(db)
                if (state["startup_digest"] is None or state["startup_expires_ms"] <= self.clock()
                        or not hmac.compare_digest(state["startup_digest"],
                                                   self._startup_digest(state["ledger_id"], nonce))):
                    raise ControlError("paid_startup_blocked")
                db.execute("UPDATE paid_release SET startup_digest=NULL, startup_expires_ms=NULL, "
                           "worker_active=1 WHERE id=1")
        except BaseException as exc:
            os.close(fd)
            if isinstance(exc, OSError):
                raise ControlError("paid_startup_blocked") from None
            raise
        self._paid_lock_fd = fd

    def finish_paid_worker(self) -> None:
        if self._paid_lock_fd is None:
            return
        with self._transaction("finish_paid") as db:
            db.execute("UPDATE paid_release SET worker_active=0 WHERE id=1")
        os.close(self._paid_lock_fd)
        self._paid_lock_fd = None

    def check_paid_worker(self) -> None:
        if self.settings.paid_release and self._paid_lock_fd is None:
            raise ControlError("service_unavailable")

    def accounting_summary(self) -> dict:
        with self._transaction("accounting_summary", immediate=False) as db:
            budget = self._check_accounting(db)
            paid_count, paid_reserved = self._paid_totals(db) if self.settings.paid_release else (0, 0)
            release = db.execute("SELECT ledger_id, worker_active FROM paid_release WHERE id=1").fetchone() \
                if self.settings.paid_release else None
            summary = {
                "lifetime_attempts": budget["calls_used"], "synthetic_attempts": budget["calls_used"] - paid_count,
                "synthetic_units": budget["committed_microusd"], "paid_attempts": paid_count,
                "paid_reserved_microusd": paid_reserved, "stopped": bool(budget["stopped"]) or _billing_stop_active(self.path),
                "ledger_id": release["ledger_id"] if release else None,
                "worker_active": bool(release["worker_active"]) if release else False,
            }
            if self.settings.evaluation_release:
                count, reserved = self._evaluation_totals(db)
                summary.update(
                    lifetime_attempts=budget["calls_used"] + count,
                    historical_paid_attempts=paid_count, historical_paid_reserved_microusd=paid_reserved,
                    paid_attempts=paid_count + count, paid_reserved_microusd=paid_reserved + reserved,
                    evaluation_attempts=count, evaluation_reserved_microusd=reserved,
                )
            return summary

    @classmethod
    def initialize(cls, settings: Settings) -> None:
        """Create a new mode-0600 ledger explicitly. Existing paths are untouched."""
        _require_sqlite()
        if settings.paid_release or settings.environment == "production" or settings.paid_calls_enabled:
            raise ControlError("paid_requires_transition")
        if settings.fixed_cost_microusd is None:
            raise ControlError("fixed_cost_required")
        path = settings.database_path
        started = monotonic_ns()
        try:
            if _billing_stop_active(path.resolve()):
                raise ControlError("billing_stopped")
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True,
                                         isolation_level=None, timeout=1)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                    raise sqlite3.DatabaseError
                db.execute("PRAGMA synchronous=FULL")
                db.executescript("BEGIN IMMEDIATE;\n" + _schema())
                db.execute(
                    "INSERT INTO budget (id, max_calls, max_cost_microusd, fixed_cost_microusd) "
                    "VALUES (1, ?, ?, ?)",
                    (settings.global_max_calls, settings.global_max_cost_microusd,
                     settings.fixed_cost_microusd),
                )
                db.commit()
        except FileExistsError:
            raise ControlError("database_already_exists") from None
        except (OSError, sqlite3.Error):
            emit_control_event("database_failure", started_ns=started, outcome="initialization")
            raise ControlError("service_unavailable") from None

    @contextmanager
    def _transaction(self, operation: str, *, immediate: bool = True,
                     request_id: str | None = None) -> Iterator[sqlite3.Connection]:
        started = monotonic_ns()
        remaining = _remaining_database_time()
        busy_seconds = min(self.busy_timeout_ms / 1000, remaining)
        deadline_limited = busy_seconds < self.busy_timeout_ms / 1000
        try:
            with closing(sqlite3.connect(
                self.path.as_uri() + "?mode=rw", uri=True, isolation_level=None,
                timeout=busy_seconds,
            )) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA synchronous=FULL")
                if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                    raise sqlite3.DatabaseError
                remaining = _remaining_database_time()
                begin_wait = min(self.busy_timeout_ms / 1000, remaining)
                deadline_limited = begin_wait < self.busy_timeout_ms / 1000
                db.execute(f"PRAGMA busy_timeout={int(begin_wait * 1000)}")
                db.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
                try:
                    _remaining_database_time()
                    yield db
                    budget = _database_budget.get()
                    if budget is not None:
                        deadline, abandoned = budget
                        if abandoned.is_set():
                            raise ControlError("request_timeout")
                        commit_wait = max(0, min(self.busy_timeout_ms / 1000, deadline - monotonic()))
                        deadline_limited = commit_wait < self.busy_timeout_ms / 1000
                        db.execute(f"PRAGMA busy_timeout={int(commit_wait * 1000)}")
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise
        except (OSError, sqlite3.Error) as exc:
            emit_control_event("database_failure", started_ns=started,
                               outcome=operation, request_id=request_id)
            _remaining_database_time()
            busy = getattr(exc, "sqlite_errorcode", 0) & 0xFF == sqlite3.SQLITE_BUSY
            raise ControlError("request_timeout" if busy and deadline_limited else "service_unavailable") from None

    def _check_accounting(self, db: sqlite3.Connection) -> sqlite3.Row:
        budget = db.execute("SELECT * FROM budget WHERE id=1").fetchone()
        if budget is None:
            raise sqlite3.DatabaseError
        fixed_cost = budget["fixed_cost_microusd"]
        paid_count = 0
        historical_filter = ""
        if self.settings.paid_release:
            paid_count, _ = self._paid_totals(db)
            if (fixed_cost != DEMO_RESERVATION_UNITS
                    or db.execute("SELECT id FROM paid_release WHERE id=1").fetchone() is None):
                raise sqlite3.DatabaseError
            historical_filter = " WHERE id NOT IN (SELECT attempt_id FROM paid_attempts)"
            if self.settings.evaluation_release:
                self._evaluation_totals(db)
                historical_filter += " AND id NOT IN (SELECT attempt_id FROM evaluation_attempts)"
            elif db.execute("SELECT 1 FROM sqlite_schema WHERE name='evaluation_attempts'").fetchone():
                raise sqlite3.DatabaseError
        elif db.execute("SELECT 1 FROM sqlite_schema WHERE name='paid_release'").fetchone() is not None:
            raise sqlite3.DatabaseError
        totals = db.execute(
            "SELECT count(*), coalesce(sum(reserved_microusd), 0), "
            "count(*) FILTER (WHERE reserved_microusd != ?) FROM attempts" + historical_filter,
            (fixed_cost,),
        ).fetchone()
        if (budget["max_calls"] != self.settings.global_max_calls
                or budget["max_cost_microusd"] != self.settings.global_max_cost_microusd
                or not 0 < fixed_cost <= budget["max_cost_microusd"]
                or (not self.settings.paid_release and self.settings.fixed_cost_microusd not in (None, fixed_cost))
                or not 0 <= budget["calls_used"] <= budget["max_calls"]
                or not 0 <= budget["committed_microusd"] <= budget["max_cost_microusd"]
                or budget["stopped"] not in (0, 1)
                or tuple(totals) != (budget["calls_used"] - paid_count, budget["committed_microusd"], 0)
                or (not budget["stopped"] and db.execute(
                    "SELECT 1 FROM attempts WHERE outcome='bound_violation' LIMIT 1"
                ).fetchone() is not None and not (
                    self.settings.paid_release and _billing_marker_exists(self.path)
                ))
                or db.execute(
                    "SELECT 1 FROM credentials c WHERE queries_used != "
                    "(SELECT count(*) FROM attempts a WHERE a.credential_id=c.id) LIMIT 1"
                ).fetchone() is not None):
            raise sqlite3.DatabaseError
        return budget

    def create_token(self, *, valid_days: int | None = None,
                     max_calls: int | None = None) -> IssuedCredential:
        days = self.settings.token_valid_days if valid_days is None else valid_days
        limit = self.settings.default_token_calls if max_calls is None else max_calls
        maximum = self.settings.credential_ceiling
        if not 1 <= days <= self.settings.max_token_valid_days or not 0 <= limit <= maximum:
            raise ControlError("invalid_token_options")
        token = generate_token()
        credential_id = str(uuid4())
        with self._transaction("create_token") as db:
            if self._check_accounting(db)["evaluation_closed_at_ms"] is not None:
                raise ControlError("evaluation_closed")
            now = self.clock()
            credential = Credential(credential_id, "chat", now, now + days * DAY_MS,
                                    None, limit, 0)
            db.execute(
                "INSERT INTO credentials (id, token_hash, activated_at_ms, expires_at_ms, "
                "max_queries) VALUES (?, ?, ?, ?, ?)",
                (credential_id, token_digest(token), now, credential.expires_at_ms, limit),
            )
            if self.settings.paid_release:
                db.execute("INSERT INTO paid_credentials (credential_id) VALUES (?)", (credential_id,))
        return IssuedCredential(credential, token)

    def list_tokens(self) -> list[Credential]:
        with self._transaction("list_tokens", immediate=False) as db:
            return [_credential(row) for row in db.execute(
                "SELECT id, scope, activated_at_ms, expires_at_ms, revoked_at_ms, "
                "max_queries, queries_used FROM credentials ORDER BY activated_at_ms, id"
            )]

    def revoke_token(self, credential_id: str) -> None:
        with self._transaction("revoke_token") as db:
            changed = db.execute(
                "UPDATE credentials SET revoked_at_ms=coalesce(revoked_at_ms, ?) WHERE id=?",
                (self.clock(), credential_id),
            ).rowcount
            if changed != 1:
                raise ControlError("invalid_credential")

    def _authenticate(self, db: sqlite3.Connection, token: str, now: int) -> Credential:
        digest = token_digest(token)
        row = db.execute("SELECT * FROM credentials WHERE token_hash=?", (digest,)).fetchone()
        if (row is None or not hmac.compare_digest(row["token_hash"], digest)
                or row["revoked_at_ms"] is not None or now < row["activated_at_ms"]):
            raise ControlError("invalid_credential")
        if now >= row["expires_at_ms"]:
            raise ControlError("credential_expired")
        if row["scope"] != "chat":
            raise ControlError("insufficient_scope")
        if self.settings.paid_release and (
            row["max_queries"] > self.settings.credential_ceiling or db.execute(
                "SELECT 1 FROM paid_credentials WHERE credential_id=?", (row["id"],),
            ).fetchone() is None
        ):
            raise ControlError("invalid_credential")
        evaluation = db.execute("SELECT evaluation_closed_at_ms FROM budget WHERE id=1").fetchone()
        if evaluation is None:
            raise sqlite3.DatabaseError
        if evaluation["evaluation_closed_at_ms"] is not None:
            raise ControlError("invalid_credential")
        return _credential(row)

    def authenticate(self, token: str, *, request_id: str | None = None) -> Credential:
        started = monotonic_ns()
        try:
            with self._transaction("authentication", immediate=False, request_id=request_id) as db:
                credential = self._authenticate(db, token, self.clock())
        except ControlError as exc:
            emit_control_event("authentication", started_ns=started, outcome=exc.code,
                               request_id=request_id)
            raise
        emit_control_event("authentication", started_ns=started, outcome="authorized",
                           credential_id=credential.id, request_id=request_id)
        return credential

    def admit(self, token: str, bucket: BUCKET, *, request_id: str | None = None) -> Credential:
        chat_limit, access_limit = self.settings.rate_limits
        limits = {"chat": chat_limit, "access": access_limit}
        limit = limits[bucket]
        started = monotonic_ns()
        credential = None
        try:
            # Unknown or inactive credentials never acquire the rate writer lock.
            self.authenticate(token, request_id=request_id)
            with self._transaction("rate_admission", request_id=request_id) as db:
                now = self.clock()
                credential = self._authenticate(db, token, now)
                db.execute("DELETE FROM rate_events WHERE admitted_at_ms <= ?", (now - WINDOW_MS,))
                count, oldest = db.execute(
                    "SELECT count(*), min(admitted_at_ms) FROM rate_events "
                    "WHERE credential_id=? AND bucket=?", (credential.id, bucket),
                ).fetchone()
                if count >= limit:
                    # If the configured limit was reduced, wait for enough events to expire.
                    if count > limit:
                        oldest = db.execute(
                            "SELECT admitted_at_ms FROM rate_events WHERE credential_id=? "
                            "AND bucket=? ORDER BY admitted_at_ms LIMIT 1 OFFSET ?",
                            (credential.id, bucket, count - limit),
                        ).fetchone()[0]
                    raise ControlError("rate_limited",
                                       retry_after=(oldest + WINDOW_MS - now + 999) // 1000)
                db.execute("INSERT INTO rate_events (credential_id, bucket, admitted_at_ms) "
                           "VALUES (?, ?, ?)", (credential.id, bucket, now))
        except ControlError as exc:
            emit_control_event("rate_admission", started_ns=started, outcome=exc.code,
                               request_id=request_id,
                               credential_id=credential.id if credential else None)
            raise
        return credential

    def prepare_chat(self, token: str, request_id: str, body: bytes) -> PreparedChat | PrivacyRefusal:
        """Only supported provider entry point. Dispatch only for a PreparedChat."""
        request_id = str(UUID(request_id))
        credential = self.admit(token, "chat", request_id=request_id)
        question = validate_question(body, self.settings)
        refusal = screen_question(question, request_id=request_id, credential_id=credential.id)
        if refusal is not None:
            return refusal
        if (self.settings.provider == "gemini" and self.settings.gemini_profile == "synthetic"
                and question != DEMO_QUESTION):
            raise ControlError("invalid_question")
        safe_question, redacted = sanitize_audit(question)
        return PreparedChat(safe_question, self._reserve(token, request_id, safe_question, redacted))

    def _reserve(self, token: str, request_id: str, safe_question: str, redacted: bool) -> Reservation:
        """Internal to prepare_chat, after authenticated admission, input validation,
        privacy screening and sanitization. Recheck credential and ledger under the writer lock.
        """
        self.check_paid_worker()
        started = monotonic_ns()
        credential = None
        try:
            with self._transaction("reservation", request_id=request_id) as db:
                now = self.clock()
                credential = self._authenticate(db, token, now)
                budget = self._check_accounting(db)
                cost = self.settings.paid_policy[1] if self.settings.paid_release else budget["fixed_cost_microusd"]
                if budget["stopped"] or _billing_stop_active(self.path):
                    raise ControlError("service_unavailable")
                if credential.remaining_queries <= 0:
                    raise ControlError("credential_quota_exhausted")
                if not self.settings.evaluation_release and budget["calls_used"] >= budget["max_calls"]:
                    raise ControlError("global_call_limit")
                if self.settings.paid_release:
                    max_calls, _, max_cost = self.settings.paid_policy
                    paid_count, paid_reserved = (
                        self._evaluation_totals(db) if self.settings.evaluation_release else self._paid_totals(db)
                    )
                    if paid_count >= max_calls:
                        raise ControlError("global_call_limit")
                    if paid_reserved + cost > max_cost:
                        raise ControlError("cost_limit")
                elif budget["committed_microusd"] + cost > budget["max_cost_microusd"]:
                    raise ControlError("cost_limit")
                reservation = Reservation(str(uuid4()), request_id, credential.id, cost)
                db.execute(
                    "INSERT INTO question_audit (request_id, credential_id, created_at_ms, "
                    "question, status, redacted) VALUES (?, ?, ?, ?, 'pending', ?)",
                    (request_id, credential.id, now, safe_question, int(redacted)),
                )
                db.execute(
                    "INSERT INTO attempts (id, request_id, credential_id, reserved_at_ms, "
                    "reserved_microusd) VALUES (?, ?, ?, ?, ?)",
                    (reservation.id, request_id, credential.id, now, cost),
                )
                db.execute("UPDATE credentials SET queries_used=queries_used+1 WHERE id=?",
                           (credential.id,))
                if self.settings.evaluation_release:
                    db.execute("INSERT INTO evaluation_attempts (attempt_id) VALUES (?)", (reservation.id,))
                elif self.settings.paid_release:
                    db.execute("INSERT INTO paid_attempts (attempt_id, reserved_microusd) VALUES (?, ?)",
                               (reservation.id, cost))
                if not self.settings.evaluation_release:
                    db.execute("UPDATE budget SET calls_used=calls_used+1, "
                               "committed_microusd=committed_microusd+? WHERE id=1",
                               (0 if self.settings.paid_release else cost,))
        except ControlError as exc:
            emit_control_event("reservation", started_ns=started, outcome=exc.code,
                               request_id=request_id, credential_id=credential.id if credential else None)
            raise
        emit_control_event("reservation", started_ns=started, outcome="committed",
                           request_id=request_id, credential_id=credential.id,
                           attempt_id=reservation.id, reserved_microusd=cost,
                           accounting_mode="paid" if self.settings.paid_release else "synthetic")
        return reservation

    def _claim_dispatch(self, prepared: PreparedChat, *, elapsed_ms: int) -> bool:
        """Consume the dispatch right once, including across workers or restart.

        Pending elapsed_ms records the time at dispatch admission. Finalization
        replaces it with the elapsed time for the complete operation.
        """
        reservation = prepared.reservation
        self.check_paid_worker()
        with self._transaction("dispatch", request_id=reservation.request_id) as db:
            self._check_accounting(db)
            if self.settings.paid_release:
                table = "evaluation_attempts" if self.settings.evaluation_release else "paid_attempts"
                if db.execute(f"SELECT 1 FROM {table} WHERE attempt_id=?", (reservation.id,)).fetchone() is None:
                    return False
            return db.execute(
                "UPDATE attempts SET elapsed_ms=? "
                "WHERE id=? AND request_id=? AND credential_id=? AND reserved_microusd=? "
                "AND outcome='pending' AND elapsed_ms IS NULL AND EXISTS ("
                "SELECT 1 FROM question_audit WHERE request_id=attempts.request_id "
                "AND credential_id=attempts.credential_id AND status='pending' AND question=?)",
                (elapsed_ms, reservation.id, reservation.request_id, reservation.credential_id,
                 reservation.reserved_microusd, prepared.question),
            ).rowcount == 1

    def check_readiness(self) -> None:
        with self._transaction("readiness", immediate=False) as db:
            self._check_accounting(db)
            db.execute("SELECT request_id FROM question_audit LIMIT 1").fetchone()
            db.execute("SELECT bucket FROM rate_events LIMIT 1").fetchone()

    def latch_billing_stop(self) -> None:
        with _billing_stop_lock:
            _billing_stops.add(self.path)

    def check_dispatch_latch(self) -> None:
        """Check the process latch without filesystem or database I/O."""
        self.check_paid_worker()
        with _billing_stop_lock:
            if self.path in _billing_stops:
                raise ControlError("service_unavailable")

    def _check_dispatch_stop(self, reservation: Reservation) -> None:
        self.check_paid_worker()
        with self._transaction("dispatch_stop", immediate=False,
                               request_id=reservation.request_id) as db:
            budget = self._check_accounting(db)
            credential = db.execute(
                "SELECT activated_at_ms, expires_at_ms, revoked_at_ms, scope "
                "FROM credentials WHERE id=?", (reservation.credential_id,),
            ).fetchone()
            now = self.clock()
            if (budget["stopped"] or budget["evaluation_closed_at_ms"] is not None
                    or _billing_stop_active(self.path) or credential is None
                    or credential["revoked_at_ms"] is not None or credential["scope"] != "chat"
                    or not credential["activated_at_ms"] <= now < credential["expires_at_ms"]):
                raise ControlError("service_unavailable")

    def finalize(
        self, reservation: Reservation, *, outcome: str, answer: ValidatedAnswer | None = None,
        elapsed_ms: int | None = None, input_tokens: int | None = None,
        output_tokens: int | None = None, known_estimate_microusd: int | None = None,
        model: str | None = None, success_deadline: float | None = None,
        usage_conflict: bool = False, stop_already_persisted: bool = False,
    ) -> bool:
        """Finalize with trusted M2B output only after evidence and privacy validation.

        Provider payloads must never enter this method as answers. Callers must wait
        for committed finalization before returning success. Repeated finalization
        returns False, and every outcome preserves the original reservation.
        """
        if (outcome == "bound_violation" or usage_conflict) and not stop_already_persisted:
            # Commit the stop independently so an audit write failure cannot roll it back.
            reason = "bound_violation" if outcome == "bound_violation" else "usage_conflict"
            self.stop_for_bound_violation(reservation, reason=reason)
        if outcome == "success":
            if answer is None or answer.status not in ANSWER_STATUSES:
                raise ValueError("Validated answer required")
            safe_answer, redacted = sanitize_audit(answer.answer)
            evidence = json.dumps(answer.evidence_ids)
            status, error_code = answer.status, None
        elif outcome in ATTEMPT_ERRORS and answer is None:
            safe_answer, evidence, redacted = None, None, False
            status, error_code = "error", ATTEMPT_ERRORS[outcome]
        else:
            raise ValueError("Invalid finalization outcome")
        started = monotonic_ns()
        with self._transaction("finalization", request_id=reservation.request_id) as db:
            row = db.execute(
                "SELECT outcome FROM attempts WHERE id=? AND request_id=? AND credential_id=?",
                (reservation.id, reservation.request_id, reservation.credential_id),
            ).fetchone()
            if row is None:
                raise sqlite3.DatabaseError
            if row["outcome"] != "pending":
                return False
            # The writer lock may have consumed the remaining time. Record an
            # expired attempt without an answer if the deadline has already passed.
            if outcome == "success" and success_deadline is not None and monotonic() >= success_deadline:
                outcome = "timeout"
                safe_answer, evidence, redacted = None, None, False
                status, error_code = "error", ATTEMPT_ERRORS[outcome]
            changed = db.execute(
                "UPDATE question_audit SET answer=?, status=?, evidence_ids_json=?, error_code=?, "
                "redacted=max(redacted, ?), completed_at_ms=? "
                "WHERE request_id=? AND credential_id=? AND status='pending'",
                (safe_answer, status, evidence, error_code, int(redacted), self.clock(),
                 reservation.request_id, reservation.credential_id),
            ).rowcount
            if changed != 1:
                raise sqlite3.DatabaseError
            db.execute(
                "UPDATE attempts SET outcome=?, elapsed_ms=?, input_tokens=?, output_tokens=?, "
                "known_estimate_microusd=? WHERE id=?",
                (outcome, elapsed_ms, input_tokens, output_tokens, known_estimate_microusd,
                 reservation.id),
            )
        emit_control_event("finalization", started_ns=started, outcome=outcome,
                           request_id=reservation.request_id, credential_id=reservation.credential_id,
                           attempt_id=reservation.id,
                           reserved_microusd=reservation.reserved_microusd,
                           input_tokens=input_tokens, output_tokens=output_tokens,
                           known_estimate_microusd=known_estimate_microusd,
                           accounting_mode="paid" if self.settings.paid_release else "synthetic",
                           elapsed_ms=elapsed_ms, model=model)
        return True

    def stop_for_bound_violation(
        self, reservation: Reservation | None = None, *,
        reason: Literal["bound_violation", "usage_conflict"] = "bound_violation",
    ) -> None:
        started = monotonic_ns()
        correlation = {
            "request_id": reservation.request_id,
            "credential_id": reservation.credential_id,
            "attempt_id": reservation.id,
        } if reservation else {}
        self.latch_billing_stop()
        marker_written = False
        try:
            self._persist_stop_marker()
            marker_written = True
        except OSError:
            emit_control_event("billing_stop", started_ns=started, outcome="marker_write_failed",
                               **correlation)
        try:
            self._persist_sqlite_stop(reservation)
        except ControlError:
            emit_control_event(
                "billing_stop", started_ns=started,
                outcome="sqlite_stop_write_failed" if marker_written else "durable_stop_failed",
                **correlation,
            )
            raise
        emit_control_event("billing_stop", started_ns=started, outcome=reason, **correlation)

    def _persist_sqlite_stop(self, reservation: Reservation | None) -> bool:
        with self._transaction("billing_stop", request_id=reservation.request_id if reservation else None) as db:
            if db.execute("UPDATE budget SET stopped=1 WHERE id=1").rowcount != 1:
                raise sqlite3.DatabaseError
        return True

    def _persist_stop_marker(self) -> None:
        # A durable marker survives a SQL write failure and contains no payload.
        marker = _billing_marker(self.path)
        try:
            fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            # A prior attempt may have created the file and failed to sync it.
            fd = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size:
                raise OSError("Invalid billing stop marker")
            os.fsync(fd)
        finally:
            os.close(fd)
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def purge_audit(self, evaluation_closed_at_ms: int) -> int:
        # Commit closure first so a transcript deletion failure cannot reopen access.
        with self._transaction("close_evaluation") as db:
            now = self.clock()
            if evaluation_closed_at_ms > now:
                raise ControlError("future_evaluation_closure")
            deadline = evaluation_closed_at_ms + self.settings.audit_retention_days * DAY_MS
            db.execute(
                "UPDATE budget SET evaluation_closed_at_ms=min(coalesce(evaluation_closed_at_ms, ?), ?), "
                "audit_purge_after_ms=min(coalesce(audit_purge_after_ms, ?), ?) WHERE id=1",
                (evaluation_closed_at_ms, evaluation_closed_at_ms, deadline, deadline),
            )
        with self._transaction("purge_audit") as db:
            evaluation = db.execute("SELECT audit_purge_after_ms FROM budget WHERE id=1").fetchone()
            if evaluation is None or evaluation["audit_purge_after_ms"] is None:
                raise sqlite3.DatabaseError
            deadline = evaluation["audit_purge_after_ms"]
            db.execute("UPDATE question_audit SET purge_after_ms=? "
                       "WHERE purge_after_ms IS NULL OR purge_after_ms > ?", (deadline, deadline))
            return db.execute("DELETE FROM question_audit WHERE purge_after_ms <= ?",
                              (self.clock(),)).rowcount
