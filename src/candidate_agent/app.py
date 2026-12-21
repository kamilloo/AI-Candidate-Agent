"""Authenticated recruitment API and its ASGI request boundary."""
import asyncio
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from time import monotonic, monotonic_ns
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jinja2 import Environment, PackageLoader, select_autoescape
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .agent import CandidateAgent, FakeProvider, GeminiProvider, Provider, load_profile
from .config import DEMO_QUESTION, PAID_HOST, ConfigurationError, Settings, load_settings, revalidate_settings
from .models import (
    AccessResponse, ChatQuestion, ChatResponse, ErrorCode, ErrorDetail, ErrorResponse,
    HealthResponse, PrivacyRefusal, RecoveryAction,
)
from .observability import (
    EventSink, RequestCorrelationMiddleware, configure_logging, emit_control_event, emit_event,
)
from .security import ControlError, valid_token_format
from .storage import WINDOW_MS, DatabaseWorker, Storage

_REPLACE_GUIDANCE = "Poproś o nowy token w dotychczasowej korespondencji rekrutacyjnej."
_UNAVAILABLE_FOR_CHAT = "Asystent nie może teraz przyjąć kolejnego pytania. Skontaktuj się z opiekunem rekrutacji."
_ERRORS: dict[ErrorCode, tuple[int, str, RecoveryAction | None]] = {
    "invalid_credential": (401, f"Nieprawidłowy token dostępu. {_REPLACE_GUIDANCE}", "request_new_token"),
    "credential_expired": (401, f"Token dostępu wygasł. {_REPLACE_GUIDANCE}", "request_new_token"),
    "insufficient_scope": (403, "Token nie uprawnia do wykonania tego żądania.", None),
    "body_too_large": (413, "Treść żądania jest zbyt duża.", None),
    "unsupported_media_type": (415, "Wyślij nieskompresowane dane w formacie application/json.", None),
    "invalid_question": (422, "Pytanie ma nieprawidłowy format lub zawiera niedozwoloną treść.", None),
    "rate_limited": (429, "Limit zapytań został przekroczony.", "retry_later"),
    "credential_quota_exhausted": (
        429, f"Wykorzystano limit zapytań dla tego tokena. {_REPLACE_GUIDANCE}", "request_new_token",
    ),
    "global_call_limit": (429, _UNAVAILABLE_FOR_CHAT, "contact_owner"),
    "cost_limit": (429, _UNAVAILABLE_FOR_CHAT, "contact_owner"),
    "invalid_provider_response": (502, "Nie udało się potwierdzić poprawności odpowiedzi.", None),
    "service_unavailable": (503, "Usługa jest chwilowo niedostępna.", None),
    "request_timeout": (504, "Przekroczono czas obsługi żądania.", None),
    "not_found": (404, "Nie znaleziono zasobu.", None),
    "method_not_allowed": (405, "Ta metoda nie jest dostępna dla tego zasobu.", None),
}
_REQUEST_ID_DOC = {"description": "Identyfikator nadany przez serwer.", "schema": {"type": "string", "format": "uuid"}}
_AUTH_ERRORS = ("invalid_credential", "credential_expired", "insufficient_scope")
_COMMON_ERRORS = ("service_unavailable", "request_timeout")
_BEARER = HTTPBearer(auto_error=False, scheme_name="ReviewerBearer")
_BASE_CSP = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
_SWAGGER_DIST = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.31.0"
_SWAGGER_JS_SRI = b"sha384-cxafBeQ+zYROeFafGFxtFbnp1ICqeS9mG7+f0WWSHzhnrUvwg9Za5CCw6wgrHA7K"
_SWAGGER_CSS_SRI = b"sha384-KX9Rx9vM1AmUNAn07bPAiZhFD4C8jdNgG6f5MRNvR+EfAxs2PmMFtUUazui7ryZQ"
_BROWSER_MARGIN_SECONDS = 3


def _chat_presentation(settings: Settings) -> dict[str, int | str | bool | None]:
    processing_notice = "Pytania nie są wysyłane do zewnętrznego dostawcy."
    synthetic_demo = settings.provider == "gemini" and settings.gemini_profile == "synthetic"
    if settings.provider == "gemini":
        source = "dane testowe" if synthetic_demo else "zatwierdzone informacje z CV kandydata"
        if settings.evaluation_release:
            source = "zatwierdzone informacje z profilu kandydata i fakty o aplikacji"
        provider = "Google Gemini Paid Services" if settings.paid_release else "Google Gemini"
        processing_notice = (
            f"Przyjęte pytania i {source} są przekazywane do {provider}. "
            "Google stosuje własne zasady przetwarzania i przechowywania danych."
        )
    chat_rate, access_rate = settings.rate_limits
    return {
        "question_chars": settings.max_question_chars,
        "browser_timeout_ms": (settings.timeout_seconds + _BROWSER_MARGIN_SECONDS) * 1000,
        "chat_rate": chat_rate,
        "access_rate": access_rate,
        "rate_window_seconds": WINDOW_MS // 1000,
        "retention_days": settings.audit_retention_days,
        "test_mode": not settings.paid_release,
        "evaluation_release": settings.evaluation_release,
        "demo_question": DEMO_QUESTION if synthetic_demo else None,
        "processing_notice": processing_notice,
    }


def _error(
    request_id: str, code: str, *, retry_after: int | None = None, allow: str | None = None,
) -> JSONResponse:
    public_code = code if code in _ERRORS else "service_unavailable"
    status, message, action = _ERRORS[public_code]
    headers = {}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if public_code == "rate_limited" and retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    if status == 405 and allow is not None:
        headers["Allow"] = allow
    body = ErrorResponse(
        request_id=UUID(request_id),
        error=ErrorDetail(code=public_code, message=message, recovery_action=action),
    )
    return JSONResponse(body.model_dump(mode="json", exclude_none=True), status, headers)


def _responses(*codes: ErrorCode) -> dict:
    responses = {200: {"headers": {"X-Request-ID": _REQUEST_ID_DOC}}}
    for code in codes:
        status, message, _ = _ERRORS[code]
        if status in responses:
            if message not in responses[status]["description"]:
                responses[status]["description"] += f" {message}"
            continue
        headers = {"X-Request-ID": _REQUEST_ID_DOC}
        if status == 401:
            headers["WWW-Authenticate"] = {"schema": {"type": "string", "const": "Bearer"}}
        if status == 429:
            headers["Retry-After"] = {
                "description": "Sekundy do kolejnej próby. Tylko dla kodu rate_limited.",
                "schema": {"type": "integer", "minimum": 1},
            }
        responses[status] = {"model": ErrorResponse, "description": message, "headers": headers}
    return responses


async def _credential(
    request: Request,
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER)],
) -> str:
    if (len(request.headers.getlist("authorization")) != 1
            or authorization is None or not valid_token_format(authorization.credentials)):
        raise ControlError("invalid_credential")
    return authorization.credentials


async def _read_question_body(request: Request, limit: int) -> bytes:
    types = request.headers.getlist("content-type")
    encodings = request.headers.getlist("content-encoding")
    if len(types) != 1 or (encodings and [v.strip().lower() for v in encodings] != ["identity"]):
        raise ControlError("unsupported_media_type")
    media, *parameters = (part.strip().lower() for part in types[0].split(";"))
    if media != "application/json" or parameters not in ([], ["charset=utf-8"], ['charset="utf-8"']):
        raise ControlError("unsupported_media_type")

    lengths = request.headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal():
            raise ControlError("invalid_question")
        declared = lengths[0].lstrip("0") or "0"
        maximum = str(limit)
        if (len(declared), declared) > (len(maximum), maximum):
            raise ControlError("body_too_large")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise ControlError("body_too_large")
        body.extend(chunk)
    if lengths and len(body) != int(declared):
        raise ControlError("invalid_question")
    return bytes(body)


def _local_demo_request(scope: Scope) -> bool:
    client, server = scope.get("client"), scope.get("server")
    if not client or not server or client[0] != "127.0.0.1" or server[0] != "127.0.0.1":
        return False
    expected_host = f"127.0.0.1:{server[1]}".encode("ascii")
    headers = scope["headers"]
    return (
        [value for name, value in headers if name == b"host"] == [expected_host]
        and not any(name == b"forwarded" or name.startswith(b"x-forwarded-") for name, _ in headers)
    )

def _paid_ingress_request(scope: Scope, settings: Settings) -> bool:
    peer = scope.get("client")
    return bool(peer and peer[0] == str(settings.caddy_peer_ip) and
                [value for name, value in scope["headers"] if name == b"host"] == [PAID_HOST.encode("ascii")])


class HttpBoundary:
    """Apply one deadline to ingestion, endpoint work and ASGI response attempts."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        state = scope["state"]
        application = scope["app"].state
        request_id = state["request_id"]
        if not getattr(application, "accepting", False):
            await self._send(_error(request_id, "service_unavailable"), state, send, monotonic() + 0.1)
            return
        settings = application.settings
        if settings.provider == "gemini":
            trusted = (_paid_ingress_request(scope, settings) if settings.paid_release
                       else _local_demo_request(scope))
            if not trusted:
                await self._send(_error(request_id, "service_unavailable"), state, send, monotonic() + 0.1)
                return

        deadline = state["request_started"] + application.settings.timeout_seconds
        state["deadline"] = deadline
        # The receiver remains available to detect a disconnect during provider
        # or audit work. Buffer at most one received ASGI message.
        incoming: asyncio.Queue[Message] = asyncio.Queue(maxsize=1)
        outgoing: list[Message] = []

        async def receive_messages() -> bool:
            try:
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return True
                    await incoming.put(message)
            except Exception:
                # The server may reject a malformed transport mid-receive.
                return False

        async def capture(message: Message) -> None:
            expected = "http.response.start" if not outgoing else "http.response.body"
            if (len(outgoing) == 2 or message["type"] != expected or message.get("more_body")):
                raise RuntimeError("Unexpected response frame")
            outgoing.append(message)

        def completed(task: asyncio.Task) -> None:
            application.operations.discard(task)
            if not task.cancelled():
                task.exception()

        reader = asyncio.create_task(receive_messages())
        operation = asyncio.create_task(self.app(scope, incoming.get, capture))
        application.operations.add(operation)
        operation.add_done_callback(completed)
        try:
            done, _ = await asyncio.wait(
                (reader, operation), timeout=max(0, deadline - monotonic()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            remaining = deadline - monotonic()
            if reader in done:
                if not reader.cancelled() and not reader.result():
                    await self._send(_error(request_id, "service_unavailable"), state, send, deadline)
                return
            if operation not in done or remaining <= 0:
                if not operation.done() and not operation.cancelling():
                    operation.cancel()
                await self._send(_error(request_id, "request_timeout"), state, send, monotonic() + 0.1)
            elif operation.cancelled() or operation.exception() is not None or len(outgoing) != 2:
                await self._send(_error(request_id, "service_unavailable"), state, send, deadline)
            else:
                await self._deliver(outgoing, state, send, deadline)
        finally:
            if not reader.done():
                reader.cancel()
            if not operation.done() and not operation.cancelling():
                operation.cancel()

    @staticmethod
    async def _send(response: JSONResponse, state: dict, send: Send, deadline: float) -> None:
        await HttpBoundary._deliver([
            {"type": "http.response.start", "status": response.status_code, "headers": response.raw_headers},
            {"type": "http.response.body", "body": response.body},
        ], state, send, deadline)

    @staticmethod
    async def _deliver(messages: list[Message], state: dict, send: Send, deadline: float) -> None:
        start, body = messages
        nonce = state.get("docs_nonce")
        csp = _BASE_CSP
        if nonce is not None:
            csp += (f"; script-src 'nonce-{nonce}' {_SWAGGER_DIST}/; "
                    f"style-src 'unsafe-inline' {_SWAGGER_DIST}/; img-src data:; connect-src 'self'")
        elif state.get("chat_page"):
            csp += "; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'"
        headers = [(key, value) for key, value in start.get("headers", []) if key != b"cache-control"]
        headers.extend([
            (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
            (b"content-security-policy", csp.encode("ascii")), (b"referrer-policy", b"no-referrer"),
        ])
        remaining = deadline - monotonic()
        if remaining <= 0:
            state["response_timed_out"] = True
            if start["status"] != 504:
                await HttpBoundary._send(
                    _error(state["request_id"], "request_timeout"), state, send, monotonic() + 0.1,
                )
            return
        try:
            async with asyncio.timeout(remaining):
                await send({**start, "headers": headers})
                if monotonic() >= deadline:
                    raise TimeoutError
                await send(body)
                if monotonic() >= deadline:
                    state["response_timed_out"] = True
        except TimeoutError:
            state["response_timed_out"] = True
        except Exception:
            # Headers may already have reached the server. Never start a second
            # response or let transport exceptions reach framework error logs.
            return


def create_app(*, settings: Settings | None = None, provider: Provider | None = None,
               paid_startup_nonce: str | None = None,
               event_sink: EventSink = emit_event) -> FastAPI:
    """Construct routes without loading runtime settings, the ledger or knowledge."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging()
        try:
            effective = load_settings() if settings is None else revalidate_settings(settings)
            if effective.paid_release != (paid_startup_nonce is not None):
                raise ConfigurationError("Paid startup authorization is required")
            storage = await asyncio.to_thread(Storage, effective)
            if effective.provider == "gemini":
                if provider is not None:
                    raise ConfigurationError("Gemini demo does not accept a replacement provider")
                backend = await asyncio.to_thread(GeminiProvider, settings=effective)
                profile = backend.demo_profile
            else:
                backend = FakeProvider() if provider is None else provider
                profile = await asyncio.to_thread(load_profile, effective.profile_path)
            worker = DatabaseWorker(paid=effective.paid_release)
            templates = Environment(
                loader=PackageLoader("candidate_agent", "templates"),
                autoescape=select_autoescape(("html",)),
            )
            presentation = _chat_presentation(effective)
            index_html = templates.get_template("index.html").render(ui=presentation)
            static = files("candidate_agent").joinpath("static")
            styles = static.joinpath("styles.css").read_bytes()
            script = static.joinpath("chat.js").read_bytes()
            app.description = (
                "Dostęp do czatu i stanu dostępu wymaga tokena Bearer od właściciela. "
                "Stan dostępu pokazuje termin ważności i liczbę pozostałych prób. "
                "Odpowiedzi mogą zawierać błędy. Sprawdzaj informacje w podanych źródłach. "
                f"{presentation['processing_notice']} "
                f"Aplikacja usuwa zapisy i kontrolowane kopie najpóźniej {effective.audit_retention_days} dni "
                "po zakończeniu oceny. Nie przesyłaj danych osobowych ani sekretów."
            )
            app.openapi_schema = None
            app.openapi()
            if effective.paid_release:
                await asyncio.to_thread(storage.start_paid_worker, paid_startup_nonce)
            agent = CandidateAgent(storage, profile, backend, database_worker=worker)
        except Exception:
            raise ConfigurationError("Nie można uruchomić usługi w wybranym trybie.") from None
        app.state.settings = effective
        app.state.storage = storage
        app.state.worker = worker
        app.state.agent = agent
        app.state.index_html = index_html
        app.state.styles = styles
        app.state.script = script
        app.state.operations = set()
        app.state.accepting = True
        try:
            yield
        finally:
            app.state.accepting = False
            started = monotonic_ns()
            operations = tuple(app.state.operations)
            for operation in operations:
                if not operation.cancelling():
                    operation.cancel()
            try:
                if operations:
                    await asyncio.wait(operations, timeout=2)
            finally:
                pending_count = sum(not operation.done() for operation in operations)
                if pending_count:
                    emit_control_event(
                        "http_shutdown", started_ns=started, outcome="unfinished",
                        pending_jobs=pending_count,
                    )
                await worker.close()
                if effective.paid_release:
                    if any(not operation.done() for operation in operations):
                        worker._terminate_paid("http_shutdown_unfinished")
                    try:
                        await asyncio.wait_for(asyncio.to_thread(storage.finish_paid_worker), timeout=2)
                    except Exception:
                        worker._terminate_paid("paid_shutdown_unconfirmed")
                        raise

    app = FastAPI(title="Asystent rekrutacyjny", version="1.0", debug=False, lifespan=lifespan,
                  docs_url=None, redoc_url=None, swagger_ui_oauth2_redirect_url=None, redirect_slashes=False)
    app.add_middleware(HttpBoundary)
    app.add_middleware(RequestCorrelationMiddleware, event_sink=event_sink)

    @app.exception_handler(ControlError)
    async def control_error(request: Request, exc: ControlError) -> JSONResponse:
        return _error(request.state.request_id, exc.code, retry_after=exc.retry_after)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _exc: RequestValidationError) -> JSONResponse:
        return _error(request.state.request_id, "invalid_question")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "service_unavailable")
        return _error(request.state.request_id, code, allow=(exc.headers or {}).get("Allow"))

    @app.post(
        "/v1/chat", response_model=ChatResponse, summary="Odpowiedź na pytanie o profil zawodowy",
        responses=_responses(
            *_AUTH_ERRORS, *_COMMON_ERRORS, "body_too_large", "unsupported_media_type",
            "invalid_question", "rate_limited", "credential_quota_exhausted",
            "global_call_limit", "cost_limit", "invalid_provider_response",
        ),
        openapi_extra={"requestBody": {"required": True, "content": {
            "application/json": {
                "schema": ChatQuestion.model_json_schema(),
                "example": {"message": "Czy kandydat zna Pythona?"},
            },
        }}},
    )
    async def chat(request: Request, token: Annotated[str, Depends(_credential)]) -> ChatResponse:
        body = await _read_question_body(request, app.state.settings.max_body_bytes)
        request_id = request.state.request_id
        result = await app.state.agent.chat(token, request_id, body, deadline=request.state.deadline)
        if isinstance(result, PrivacyRefusal):
            return ChatResponse(request_id=UUID(request_id), status=result.status,
                                answer=result.answer, evidence=())
        answer, evidence = result
        return ChatResponse(request_id=UUID(request_id), status=answer.status,
                            answer=answer.answer, evidence=evidence)

    @app.get("/v1/access", response_model=AccessResponse, summary="Ważność tokena i limit zapytań",
             responses=_responses(*_AUTH_ERRORS, *_COMMON_ERRORS, "rate_limited"))
    async def access(request: Request, token: Annotated[str, Depends(_credential)]) -> AccessResponse:
        credential = await app.state.worker.run(
            request.state.deadline, app.state.storage.admit, token, "access",
            request_id=request.state.request_id,
        )
        expires = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=credential.expires_at_ms)
        return AccessResponse(
            request_id=UUID(request.state.request_id), expires_at=expires,
            max_queries=credential.max_queries, remaining_queries=credential.remaining_queries,
        )

    @app.get("/v1/health", response_model=HealthResponse, summary="Gotowość usługi",
             responses=_responses(*_COMMON_ERRORS))
    async def health(request: Request) -> HealthResponse:
        # A short readiness check covers ledger availability independently of
        # whether chat is authorized to spend or the evaluation is closed.
        try:
            await app.state.worker.run(min(request.state.deadline, monotonic() + 0.25),
                                       app.state.storage.check_readiness)
        except ControlError:
            raise ControlError("service_unavailable") from None
        return HealthResponse()

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def shell(request: Request) -> HTMLResponse:
        request.state.chat_page = True
        return HTMLResponse(app.state.index_html)

    @app.get("/static/styles.css", include_in_schema=False)
    async def chat_styles() -> Response:
        return Response(app.state.styles, media_type="text/css")

    @app.get("/static/chat.js", include_in_schema=False)
    async def chat_script() -> Response:
        return Response(app.state.script, media_type="text/javascript")

    @app.get("/docs", response_class=HTMLResponse, include_in_schema=False)
    async def docs(request: Request) -> HTMLResponse:
        nonce = secrets.token_urlsafe(18)
        request.state.docs_nonce = nonce
        swagger = get_swagger_ui_html(
            openapi_url="/openapi.json", title="Dokumentacja API asystenta rekrutacyjnego",
            swagger_js_url=_SWAGGER_DIST + "/swagger-ui-bundle.js",
            swagger_css_url=_SWAGGER_DIST + "/swagger-ui.css",
            swagger_favicon_url="data:,",
            swagger_ui_parameters={"persistAuthorization": False, "validatorUrl": None},
        )
        html = swagger.body.replace(b"<script>", f'<script nonce="{nonce}">'.encode("ascii"))
        html = html.replace(
            b"<script src=", b'<script crossorigin="anonymous" integrity="' + _SWAGGER_JS_SRI + b'" src=', 1,
        )
        html = html.replace(
            b'rel="stylesheet"', b'rel="stylesheet" crossorigin="anonymous" integrity="' + _SWAGGER_CSS_SRI + b'"', 1,
        )
        return HTMLResponse(html)

    return app
