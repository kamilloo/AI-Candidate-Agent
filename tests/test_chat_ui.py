"""Offline template, asset and public-settings contracts for the browser chat."""
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from candidate_agent import app as api
from candidate_agent.config import Settings
from candidate_agent.storage import Storage

from test_app import settings  # noqa: F401


class FormControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = {}
        self.labels = set()
        self.scripts = []
        self.links = []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if "id" in attributes:
            self.elements[attributes["id"]] = (tag, attributes)
        if tag == "label":
            self.labels.add(attributes.get("for"))
        if tag == "script":
            self.scripts.append(attributes.get("src"))
        if tag == "a":
            self.links.append(attributes)


def test_polish_template_controls_and_notice_from_another_working_directory(settings, monkeypatch, tmp_path):
    Storage.initialize(settings)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    with TestClient(api.create_app(settings=settings)) as client:
        response = client.get("/")
    assert response.status_code == 200 and 'lang="pl"' in response.text
    for copy in (
        "Asystent rekrutacyjny", "Tryb testowy", "Pytania nie są wysyłane do zewnętrznego dostawcy.",
        "Pytania dotyczące prywatnych danych osobowych kandydata są odrzucane przed przekazaniem zapytania do modelu AI.",
        "rozmowy", "właściciel aplikacji", "Odpowiedzi mogą zawierać błędy.",
        "Pytanie o kandydata", "Ważność do (czas polski)", "Odśwież limit",
        "Identyfikator żądania czatu", "Identyfikator ostatniego żądania dostępu",
        "Napisz do", "Kopiuj wiadomość", "Portfolio", "Dokumentacja API", "CV (PDF)",
    ):
        assert copy in response.text
    assert response.text.index("Prywatność i zapis rozmowy") < response.text.index('id="chat-form"')
    form = FormControls()
    form.feed(response.text)
    for identifier in ("reviewer-token", "question", "request-id", "access-request-id", "recovery-request"):
        assert identifier in form.labels
        assert "name" not in form.elements[identifier][1]
    assert form.elements["reviewer-token"][1]["type"] == "password"
    assert form.elements["reviewer-token"][1]["autocomplete"] == "off"
    assert "maxlength" not in form.elements["question"][1]
    assert "disabled" in form.elements["chat-fields"][1]
    assert "disabled" in form.elements["send-question"][1]
    assert form.scripts == ["/static/chat.js"]
    assert form.elements["access-form"][1]["method"] == "post"
    header = FormControls()
    header.feed(response.text.split("</header>", 1)[0])
    assert [link["href"] for link in header.links] == ["https://kamilpietka.dev", "/docs"]
    [cv] = [link for link in form.links if link["href"].endswith(".pdf")]
    assert cv["href"] == "https://kamilpietka.dev/assets/kamil-pietka-cv.pdf"
    assert cv["target"] == "_blank" and set(cv["rel"].split()) == {"noopener", "noreferrer"}
    assert 'Napisz do <a href="mailto:kamil.pietka85@gmail.com">kamil.pietka85@gmail.com</a>.' in response.text
    assert "hidden" in form.elements["recovery-action"][1]


def test_public_limits_follow_effective_settings_and_keep_accounting_private(settings):
    private_settings = settings.model_copy(update={
        "max_question_chars": 117,
        "max_body_bytes": 2048,
        "timeout_seconds": 9,
        "chat_rate_per_minute": 4,
        "access_rate_per_minute": 2,
        "default_token_calls": 19,
        "token_valid_days": 5,
        "global_max_calls": 31,
        "global_max_cost_microusd": 3_120_000,
        "fixed_cost_microusd": 31_234,
        "audit_retention_days": 4,
        "model": "private-model-marker-123",
        "max_billable_input_tokens": 9123,
        "max_billable_output_tokens": 4556,
    })
    Storage.initialize(private_settings)
    active_settings = private_settings.model_copy(update={"fixed_cost_microusd": None})
    with TestClient(api.create_app(settings=active_settings)) as client:
        html = client.get("/").text
    for value in (
        'data-question-limit="117"', 'data-timeout-ms="12000"', 'data-rate-window-seconds="60"',
        "0 / 117 znaków", "w ciągu 60 s", "do 4 pytań i osobno do 2 sprawdzeń",
        "najpóźniej 4 dni", "Przydzielone próby", "Pozostałe próby",
    ):
        assert value in html
    for private in (
        "private-model-marker-123", "9123", "4556", "5596", "0,005596",
        str(private_settings.database_path), str(private_settings.profile_path),
        "Fikcyjna", "synthetic-cv.pdf", "global_max_cost_microusd", "provider_api_key",
        "Jesteś asystentem rekrutacyjnym.", "gemini-3.1-flash-lite", "31 prób",
        "3,12 USD", "2048 B", "0,031234", "Format odpowiedzi modelu",
    ):
        assert private not in html


def test_jinja_autoescaping_remains_enabled(settings, monkeypatch):
    Storage.initialize(settings)
    presentation = api._chat_presentation

    def with_untrusted_marker(*args):
        ui = presentation(*args)
        ui["processing_notice"] = '<em id="escape-marker">test</em>'
        return ui

    monkeypatch.setattr(api, "_chat_presentation", with_untrusted_marker)
    with TestClient(api.create_app(settings=settings)) as client:
        html = client.get("/").text
    assert "<em" not in html
    assert "&lt;em" in html and "escape-marker" in html


def test_chat_assets_and_csp_are_narrow_and_do_not_create_business_routes(settings):
    Storage.initialize(settings)
    with TestClient(api.create_app(settings=settings)) as client:
        home = client.get("/", headers={"Origin": "https://example.invalid", "X-Request-ID": "caller"})
        styles = client.get("/static/styles.css")
        script = client.get("/static/chat.js")
        swagger = client.get("/docs")
        spec = client.get("/openapi.json").json()
        assert "Pytania nie są wysyłane do zewnętrznego dostawcy" in spec["info"]["description"]
        for path in ("/static/index.html", "/static/schema.sql", "/static/missing.js", "/admin",
                     "/v1/transcripts", "/v1/config", "/v1/tokens"):
            assert client.get(path).status_code == 404

    policies = set(home.headers["Content-Security-Policy"].split("; "))
    assert policies == {
        "default-src 'none'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'none'",
        "object-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'",
    }
    assert "cdn.jsdelivr.net" in swagger.headers["Content-Security-Policy"]
    assert "cdn.jsdelivr.net" not in home.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in home.headers["Content-Security-Policy"]
    assert "unsafe-eval" not in home.headers["Content-Security-Policy"]
    assert styles.headers["Content-Type"].startswith("text/css")
    assert script.headers["Content-Type"].startswith("text/javascript")
    assert styles.status_code == script.status_code == home.status_code == 200
    assert "access-control-allow-origin" not in home.headers
    for response in (home, styles, script):
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["X-Request-ID"] != "caller"
        assert "set-cookie" not in response.headers
    assert set(spec["paths"]) == {"/v1/chat", "/v1/access", "/v1/health"}
    for forbidden in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "console.",
                      "innerHTML", "insertAdjacentHTML", "Fikcyjna", "example.invalid"):
        assert forbidden not in script.text
    assert "https://" not in script.text and "https://" not in styles.text
    assert "textContent" in script.text
    assert 'byId("recovery-action")' in script.text
    assert "korespondencji" not in script.text
    assert "Identyfikator zgłoszenia" in script.text
    assert 'credentials: "omit"' in script.text and 'redirect: "error"' in script.text
    assert 'JSON.stringify({message: ui.question.value})' in script.text


@pytest.mark.parametrize("configured", [True, False])
def test_configured_accounting_remains_out_of_reviewer_surfaces(settings, configured):
    active = Settings(
        environment="test", database_path=settings.database_path, profile_path=settings.profile_path,
        fixed_cost_microusd=35_000, max_billable_input_tokens=16384 if configured else None,
        max_billable_output_tokens=1000 if configured else None,
    )
    Storage.initialize(active)
    with TestClient(api.create_app(settings=active)) as client:
        html = client.get("/").text
        description = client.get("/openapi.json").json()["info"]["description"]
    for text in (html, description):
        assert "16384" not in text and "0,035" not in text
        assert "rezerwacj" not in text.lower() and "rozlicze" not in text.lower()
