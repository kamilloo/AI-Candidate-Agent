"""Request correlation and safe metadata-only event foundation."""
from contextvars import ContextVar
from time import monotonic_ns
from typing import Callable
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
EventSink = Callable[..., None]


def current_request_id() -> str | None:
    return _request_id.get()


def configure_logging() -> None:
    """Use the approved structlog dependency, with no silent fallback."""
    import structlog

    structlog.configure(
        processors=[structlog.processors.add_log_level,
                    structlog.processors.TimeStamper(fmt="iso", utc=True),
                    structlog.processors.JSONRenderer()],
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


def emit_event(event: str, *, request_id: str, status_code: int | None,
               elapsed_ms: int, outcome: str) -> None:
    """Narrow allowlist of fields; never accept arbitrary request payloads."""
    import structlog

    structlog.get_logger().info(event, request_id=request_id,
                                status_code=status_code, elapsed_ms=elapsed_ms,
                                outcome=outcome)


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
        scope.setdefault("state", {})["request_id"] = request_id
        started = monotonic_ns()
        status_code = None
        outcome = "interrupted"

        async def send_with_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() != b"x-request-id"]
                message = {**message, "headers": [*headers,
                           (b"x-request-id", request_id.encode("ascii"))]}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
            outcome = "completed" if status_code is not None else "interrupted"
        finally:
            try:
                self.event_sink("request_completed", request_id=request_id,
                                status_code=status_code,
                                elapsed_ms=(monotonic_ns() - started) // 1_000_000,
                                outcome=outcome)
            finally:
                _request_id.reset(token)


def emit_control_event(
    event: str, *, started_ns: int, outcome: str, request_id: str | None = None,
    credential_id: str | None = None, attempt_id: str | None = None,
    reserved_microusd: int | None = None, input_tokens: int | None = None,
    output_tokens: int | None = None, known_estimate_microusd: int | None = None,
    elapsed_ms: int | None = None, model: str | None = None,
    reported_total_tokens: int | None = None, reported_output_tokens: int | None = None,
    potential_output_tokens: int | None = None,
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
    for key, value in (("input_tokens", input_tokens), ("output_tokens", output_tokens),
                       ("known_estimate_microusd", known_estimate_microusd), ("model", model),
                       ("reported_total_tokens", reported_total_tokens),
                       ("reported_output_tokens", reported_output_tokens),
                       ("potential_output_tokens", potential_output_tokens)):
        if value is not None:
            fields[key] = value
    if event == "privacy_request_blocked":
        fields.update(status="privacy_restricted", llm_called=False, cost_usd=0)
    structlog.get_logger().info(event, **fields)
