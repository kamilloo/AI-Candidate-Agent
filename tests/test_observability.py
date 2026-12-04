import asyncio
import json
from uuid import UUID

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from candidate_agent.observability import (
    RequestCorrelationMiddleware, configure_logging, current_request_id, emit_event,
)


def test_request_ids_and_metadata_allowlist():
    events = []
    app = FastAPI()
    app.add_middleware(RequestCorrelationMiddleware,
                       event_sink=lambda event, **fields: events.append({"event": event, **fields}))

    @app.get("/test")
    async def endpoint(request: Request):
        return {"id": current_request_id(), "state_id": request.state.request_id}

    with TestClient(app) as client:
        first = client.get("/test?secret=synthetic-secret", headers={"X-Request-ID": "spoofed"})
        second = client.get("/test", headers={"Authorization": "Bearer synthetic-secret"})
    a, b = first.headers["X-Request-ID"], second.headers["X-Request-ID"]
    assert UUID(a).version == UUID(b).version == 4
    assert a != b and a != "spoofed"
    assert first.json() == {"id": a, "state_id": a}
    assert [event["request_id"] for event in events] == [a, b]
    assert all(event["status_code"] == 200 and event["elapsed_ms"] >= 0 for event in events)
    assert "synthetic-secret" not in json.dumps(events)
    assert current_request_id() is None


def test_exception_resets_context_and_does_not_log_raw_exception():
    events = []

    async def broken(scope, receive, send):
        assert current_request_id() is not None
        raise RuntimeError("synthetic-secret")

    async def run():
        middleware = RequestCorrelationMiddleware(broken, lambda event, **fields: events.append(fields))
        with pytest.raises(RuntimeError):
            await middleware({"type": "http"}, None, None)
        assert current_request_id() is None

    asyncio.run(run())
    assert events[0]["outcome"] == "interrupted"
    assert events[0]["status_code"] is None
    assert "synthetic-secret" not in json.dumps(events)


def test_real_structlog_json(capsys):
    pytest.importorskip("structlog", reason="Approved structlog dependency unavailable in offline environment")
    configure_logging()
    emit_event("request_completed", request_id="synthetic-id", status_code=200,
               elapsed_ms=1, outcome="completed")
    result = json.loads(capsys.readouterr().out)
    assert result["request_id"] == "synthetic-id" and result["event"] == "request_completed"
    assert result["level"] == "info" and "timestamp" in result
