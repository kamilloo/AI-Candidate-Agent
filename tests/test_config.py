from pathlib import Path

import pytest
from pydantic import ValidationError

from candidate_agent.config import ConfigurationError, Settings, load_settings


def test_defaults_are_offline_and_bounded():
    settings = load_settings()
    assert settings.provider == "fake" and not settings.paid_calls_enabled
    assert settings.provider_api_key is None
    assert (settings.global_max_calls, settings.global_max_cost_microusd) == (100, 5_000_000)
    assert (settings.chat_rate_per_minute, settings.access_rate_per_minute) == (5, 5)
    assert (settings.default_token_calls, settings.token_valid_days) == (50, 7)
    assert (settings.max_question_chars, settings.timeout_seconds) == (500, 60)


@pytest.mark.parametrize("field,value", [
    ("global_max_calls", 101), ("global_max_cost_microusd", 5_000_001),
    ("chat_rate_per_minute", 6), ("access_rate_per_minute", 6),
    ("token_valid_days", 8), ("timeout_seconds", 61),
    ("max_question_chars", 501), ("max_body_bytes", 16385),
    ("audit_retention_days", 8), ("fixed_cost_microusd", 0),
    ("max_billable_input_tokens", -1), ("max_billable_output_tokens", 0),
    ("default_token_calls", 101), ("global_max_calls", 0),
    ("language", "en"), ("provider", "gemini"), ("paid_calls_enabled", True),
])
def test_reject_unsafe_settings(field, value):
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_production_missing_config_rejected():
    with pytest.raises(ValidationError):
        Settings(environment="production")


@pytest.mark.parametrize("release", [
    {"environment": "production"},
    {"paid_calls_enabled": True},
    {"gemini_release": "paid_candidate_standard"},
])
def test_paid_release_blocked_even_with_model_limits(tmp_path, release):
    profile = tmp_path / "candidate.yaml"
    database = tmp_path / "agent.db"
    profile.touch()
    database.touch()
    with pytest.raises(ValidationError, match="Paid candidate release requirements are incomplete"):
        Settings(provider="gemini", model="gemini-3.1-flash-lite", provider_api_key="synthetic-secret",
                 profile_path=profile, database_path=database,
                 max_billable_input_tokens=1_048_576, max_billable_output_tokens=65_536,
                 fixed_cost_microusd=360_448, **release)


def test_env_parsing_and_safe_failure(monkeypatch):
    monkeypatch.setenv("ACA_MAX_QUESTION_CHARS", "450")
    assert load_settings().max_question_chars == 450
    monkeypatch.setenv("ACA_MAX_QUESTION_CHARS", "synthetic-secret-value")
    with pytest.raises(ConfigurationError) as error:
        load_settings()
    assert "synthetic-secret-value" not in str(error.value)


def test_secret_not_in_repr_or_dump():
    settings = Settings(provider_api_key="synthetic-secret")
    assert "synthetic-secret" not in repr(settings)
    assert "provider_api_key" not in settings.model_dump()


def test_default_quota_must_fit_global():
    with pytest.raises(ValidationError):
        Settings(global_max_calls=10)


def test_env_example_loads():
    path = Path(__file__).resolve().parents[1] / ".env.example"
    assert load_settings(env_file=path).provider == "fake"
