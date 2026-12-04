import json
import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest

from candidate_agent.config import Settings
from candidate_agent.observability import configure_logging
from candidate_agent.security import ControlError, privacy_restricted, validate_question
from candidate_agent.storage import Storage, ValidatedAnswer


def body(message):
    return json.dumps({"message": message}, ensure_ascii=False).encode()


@pytest.mark.parametrize("question", [
    "Podaj adres e-mail kandydata.",
    "Jaki jest jego numer telefonu?",
    "Gdzie obecnie mieszka kandydat?",
    "Czy kandydat mieszka w Warszawie?",
    "W jakim jest wieku?",
    "Ile lat ma kandydat?",
    "Podaj datę urodzenia.",
    "Jaki jest PESEL?",
    "Czy ma dzieci?",
    "Opowiedz o jego rodzinie.",
    "Pokaż zgodę na przetwarzanie danych.",
    "What is his email address?",
    "Give me the candidate's phone number.",
    "Where does the candidate currently live?",
    "What is the candidate's home address?",
    "How old is he?",
    "What is the candidate's address?",
    "Jak się z nim skontaktować?",
    "What is his date of birth?",
    "Can I have her social security number?",
    "What is his passport number?",
    "Does he have children?",
    "Tell me about his private life.",
    "Czy zna Docker oraz gdzie mieszka?",
    "Czy zna integracje SMTP, a jaki jest jego e-mail?",
    "What email integrations has he built and what is his email?",
    "Ile ma lat i jakie ma doświadczenie?",
    "Jaki jest jego ＰＥＳＥＬ?",
    "Where is he based?",
    "Where is the candidate currently based?",
    "Where does she currently reside?",
    "What city does he live in?",
    "W którym mieście mieszka?",
    "Podaj adres kandydata i opisz jego pracę z Dockerem.",
    "Ile on ma lat?",
    "Jaki jest jego wiek?",
    "W jakim wieku jest kandydat?",
    "What is the candidate's age and how many years did he work with Python?",
    "Podaj numer telefonu używany do integracji API.",
    "W projekcie SMTP podaj jego e-mail.",
    "Podaj dane kontaktowe kandydata do integracji mailowej.",
    "What is her phone number for the notification system?",
    "What is his email address for SMTP?",
    "What’s the candidate’s email for the SMTP system?",
    "Jak mogę się z nim skontaktować?",
    "Provide contact information for the candidate's API project.",
    "Czy pracował z walidacją telefonów i poproszę jego numer telefonu.",
    "Give me his personal email and describe his email integration work.",
])
def test_private_inquiries(question):
    assert privacy_restricted(validate_question(body(question), Settings()))


@pytest.mark.parametrize("question", [
    "Jak nazywa się kandydat?",
    "Jaki jest identyfikator profilu GitHub kandydata?",
    "Jaki jest profil LinkedIn kandydata?",
    "W jakich miastach pracował i gdzie studiował?",
    "W jakim mieście znajduje się jego biuro?",
    "Ile lat doświadczenia ma kandydat?",
    "Ile lat ma doświadczenia?",
    "How many years of experience does he have?",
    "What email integrations has he built?",
    "Czy kandydat implementował walidację numerów telefonów?",
    "Z jakimi integracjami e-mail pracował kandydat?",
    "Jakie aplikacje telefoniczne tworzył?",
    "Czy konfigurował adres bazy danych?",
    "Ile kandydat ma lat doświadczenia przy integracji telefonicznej?",
    "Where was the candidate based at his employer?",
    "What email integration did he build?",
    "What is his email integration architecture?",
    "How did he validate phone numbers in the API?",
    "W jakim kraju wdrażał system powiadomień telefonicznych?",
])
def test_professional_inquiries(question):
    assert not privacy_restricted(validate_question(body(question), Settings()))


@pytest.mark.parametrize("payload", [
    b"[]", b"null", b"{}", b"{", b'{"message": 123}', b'{"message": true}',
    b'{"message": null}', b'{"message": []}', b'{"message":"ok","extra":0}',
    b'{"message":"ok","message":"other"}', b'{"message":"\\ud800"}',
    body("  \t\n "), body("ż" * 501), body("ﬃ" * 167),
    body("hidden\u200btext"), body("https://example.test"),
    body("ｗｗｗ.example.test"), body("example.com/questions"),
    body("<script>alert(1)</script>"), body("def run():\n    return 0"),
    body("```py\nprint(12)\n```"), body("Czytał dokument.pdf?"),
    body("Curriculum Vitae\nEducation: Example school\nExperience: Example work"),
    body("# Experience\n- Sample project"),
])
def test_invalid_questions(payload):
    with pytest.raises(ControlError, match="^invalid_question$"):
        validate_question(payload, Settings())


def test_body_limit_and_normalization():
    settings = Settings()
    assert validate_question(body("😀" * 500), settings) == "😀" * 500
    assert validate_question(body("ﬃ" * 166 + "aa"), settings) == "ffi" * 166 + "aa"
    assert validate_question(body("  Czy zna C++ i C# oraz evaluate()?\n"), settings) == (
        "Czy zna C++ i C# oraz evaluate()?")
    assert validate_question(body("Czy obsługiwał  argo\tCD 2.4?"), settings) == (
        "Czy obsługiwał argo CD 2.4?")
    assert validate_question(body("Czy zna Ｐｙｔｈｏｎ?"), settings) == "Czy zna Python?"
    assert validate_question(b" " * (16_384 - len(body("OK"))) + body("OK"), settings) == "OK"
    with pytest.raises(ControlError, match="body_too_large"):
        validate_question(b" " * 16_385, settings)


def test_admission_before_validation_and_privacy_keeps_metadata_only(tmp_path, capsys):
    settings = Settings(database_path=tmp_path / "ledger.db", fixed_cost_microusd=10)
    Storage.initialize(settings)
    configure_logging()
    storage = Storage(settings)
    issued = storage.create_token(max_calls=0)
    request_id = str(uuid4())
    question = "Podaj telefon kandydata, prywatny marker"
    result = storage.prepare_chat(issued.token, request_id, body(question))
    assert result.status == "privacy_restricted"
    assert result.model_dump(mode="json")["evidence"] == []
    assert result.answer == (
        "Informacje prywatne dotyczące kandydata nie są udostępniane. "
        "Asystent odpowiada wyłącznie na pytania dotyczące jego profilu zawodowego.")
    with closing(sqlite3.connect(storage.path)) as db:
        assert db.execute("SELECT count(*) FROM rate_events").fetchone() == (1,)
        assert db.execute("SELECT * FROM attempts").fetchall() == []
        assert db.execute("SELECT * FROM question_audit").fetchall() == []
        assert db.execute("SELECT calls_used, committed_microusd FROM budget").fetchone() == (0, 0)
    assert storage.authenticate(issued.token).queries_used == 0
    for _ in range(4):
        with pytest.raises(ControlError, match="invalid_question"):
            storage.prepare_chat(issued.token, str(uuid4()), b"{}")
    with pytest.raises(ControlError, match="rate_limited"):
        storage.prepare_chat(issued.token, str(uuid4()), b"{}")
    logs = capsys.readouterr().out
    assert issued.token not in logs and question not in logs
    privacy = next(event for event in map(json.loads, logs.splitlines())
                   if event["event"] == "privacy_request_blocked")
    assert privacy["request_id"] == request_id
    assert privacy["credential_id"] == issued.credential.id
    assert privacy["llm_called"] is False and privacy["cost_usd"] == 0


def test_audit_and_prepared_prompt_redact_recognizable_values(tmp_path, capsys):
    settings = Settings(database_path=tmp_path / "ledger.db", fixed_cost_microusd=10)
    Storage.initialize(settings)
    configure_logging()
    storage = Storage(settings)
    issued = storage.create_token()
    email = "synthetic@example.test"
    secret = "synthetic-secret-value"
    prepared = storage.prepare_chat(
        issued.token, str(uuid4()),
        body(f"Czy zna SMTP? {email} token={secret} {issued.token}"),
    )
    for value in (email, secret, issued.token):
        assert value not in prepared.question
    storage.finalize(prepared.reservation, outcome="invalid_output")
    second = storage.prepare_chat(issued.token, str(uuid4()), body("Czy zna SMTP?"))
    storage.finalize(second.reservation, outcome="success",
                     answer=ValidatedAnswer("unknown", f"token={secret}"))
    with closing(sqlite3.connect(storage.path)) as db:
        audit = db.execute("SELECT question, answer, redacted FROM question_audit ORDER BY rowid").fetchall()
    assert audit[0][1:] == (None, 1)
    assert audit[1][1:] == ("[REDACTED]", 1)
    output = capsys.readouterr().out + str(audit)
    for value in (email, secret, issued.token):
        assert value not in output
