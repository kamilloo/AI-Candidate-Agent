"""Request correlation and safe metadata-only event foundation."""
import logging
from contextvars import ContextVar
from enum import StrEnum
from time import monotonic_ns
from typing import Callable, Literal
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
EventSink = Callable[..., None]


class ProviderRejectionReason(StrEnum):
    ENVELOPE = "provider_envelope"
    USAGE = "provider_usage"
    JSON = "model_json"
    SCHEMA = "model_schema"
    EVIDENCE = "evidence_mismatch"
    PRIVACY = "output_privacy"


def current_request_id() -> str | None:
    return _request_id.get()


def configure_logging() -> None:
    """Use the approved structlog dependency, with no silent fallback."""
    import structlog

    for name in ("uvicorn.access", "httpx", "httpcore", "google.genai"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)

    structlog.configure(
        processors=[structlog.processors.add_log_level,
                    structlog.processors.TimeStamper(fmt="iso", utc=True),
                    structlog.processors.JSONRenderer()],
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


def emit_event(event: str, *, request_id: str, status_code: int | None,
               elapsed_ms: int, outcome: str, delivery: str | None = None) -> None:
    """Narrow allowlist of fields; never accept arbitrary request payloads."""
    import structlog

    structlog.get_logger().info(event, request_id=request_id,
                                status_code=status_code, elapsed_ms=elapsed_ms,
                                outcome=outcome, delivery=delivery)


class RequestCorrelationMiddleware:
    """Generate an independent UUID at ingress, ignoring client-supplied IDs."""

    def __init__(self, app: ASGIApp, event_sink: EventSink = emit_event) -> None:
        self.app = app
        self.event_sink = event_sink

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = str(uuid4())
        token = _request_id.set(request_id)
        state = scope.setdefault("state", {})
        started = monotonic_ns()
        state.update(request_id=request_id, request_started=started / 1_000_000_000)
        status_code = None
        response_complete = False

        async def send_with_id(message: Message) -> None:
            nonlocal status_code, response_complete
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() != b"x-request-id"]
                message = {**message, "headers": [*headers,
                           (b"x-request-id", request_id.encode("ascii"))]}
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                response_complete = True

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            try:
                outcome = "interrupted"
                if status_code == 504 or state.get("response_timed_out"):
                    outcome = "timeout"
                elif response_complete:
                    outcome = "completed"
                delivery = "completed" if response_complete else (
                    "not_attempted" if status_code is None else "attempted"
                )
                self.event_sink("request_completed", request_id=request_id,
                                status_code=status_code,
                                elapsed_ms=(monotonic_ns() - started) // 1_000_000,
                                outcome=outcome, delivery=delivery)
            except Exception:
                # The operational sink has no authority over an HTTP response.
                pass
            finally:
                _request_id.reset(token)


def emit_control_event(
    event: str, *, started_ns: int, outcome: str, request_id: str | None = None,
    credential_id: str | None = None, attempt_id: str | None = None,
    reserved_microusd: int | None = None, input_tokens: int | None = None,
    output_tokens: int | None = None, known_estimate_microusd: int | None = None,
    elapsed_ms: int | None = None, model: str | None = None,
    reported_total_tokens: int | None = None, reported_output_tokens: int | None = None,
    potential_output_tokens: int | None = None, pending_jobs: int | None = None,
    accounting_mode: Literal["paid", "synthetic"] | None = None,
    rejection_reason: ProviderRejectionReason | None = None,
) -> None:
    """Emit internal control codes and server-generated correlation IDs only."""
    import structlog

    fields = {
        "request_id": request_id or current_request_id(),
        "credential_id": credential_id,
        "attempt_id": attempt_id,
        "elapsed_ms": elapsed_ms if elapsed_ms is not None else (monotonic_ns() - started_ns) // 1_000_000,
        "outcome": outcome,
    }
    if reserved_microusd is not None:
        fields["reserved_microusd"] = reserved_microusd
    if isinstance(rejection_reason, ProviderRejectionReason):
        fields["rejection_reason"] = rejection_reason.value
    for key, value in (("input_tokens", input_tokens), ("output_tokens", output_tokens),
                       ("known_estimate_microusd", known_estimate_microusd), ("model", model),
                       ("reported_total_tokens", reported_total_tokens),
                       ("reported_output_tokens", reported_output_tokens),
                       ("potential_output_tokens", potential_output_tokens),
                       ("pending_jobs", pending_jobs), ("accounting_mode", accounting_mode)):
        if value is not None:
            fields[key] = value
    if event == "privacy_request_blocked":
        fields.update(status="privacy_restricted", llm_called=False, cost_usd=0)
    try:
        structlog.get_logger().info(event, **fields)
    except Exception:
        # Protected audit persistence is enforced separately by Storage.
        pass
