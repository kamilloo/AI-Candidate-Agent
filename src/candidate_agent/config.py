"""Validated non-public settings. No configuration is loaded at import time."""
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

GEMINI_MODEL = "gemini-3.1-flash-lite"
DEMO_QUESTION = "Co opisuje fikcyjny profil testowy?"
DEMO_RESERVATION_UNITS = 50_000
DEMO_INPUT_TOKEN_LIMIT = 16_384
DEMO_OUTPUT_TOKEN_LIMIT = 1_000


class ConfigurationError(RuntimeError):
    """Safe startup error: do not expose raw validation inputs."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ACA_", env_file=None, extra="forbid",
        hide_input_in_errors=True, frozen=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    provider: Literal["fake", "gemini"] = "fake"
    paid_calls_enabled: bool = False
    gemini_free_tier_confirmed: bool = False
    gemini_synthetic_accounting_approved: bool = False
    gemini_profile: Literal["synthetic", "candidate"] = "synthetic"
    gemini_candidate_data_authorized: bool = False
    database_path: Path = Path("private/agent.db")
    profile_path: Path = Path("data/candidate.example.yaml")
    provider_api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    model: str | None = None
    max_billable_input_tokens: Annotated[int, Field(gt=0)] | None = None
    max_billable_output_tokens: Annotated[int, Field(gt=0)] | None = None
    fixed_cost_microusd: Annotated[int, Field(gt=0, le=5_000_000)] | None = None
    max_question_chars: Annotated[int, Field(gt=0, le=500)] = 500
    max_body_bytes: Annotated[int, Field(gt=0, le=16_384)] = 16_384
    timeout_seconds: Annotated[int, Field(gt=0, le=60)] = 60
    chat_rate_per_minute: Annotated[int, Field(gt=0, le=5)] = 5
    access_rate_per_minute: Annotated[int, Field(gt=0, le=5)] = 5
    token_valid_days: Annotated[int, Field(gt=0, le=7)] = 7
    default_token_calls: Annotated[int, Field(gt=0, le=100)] = 50
    global_max_calls: Annotated[int, Field(gt=0, le=100)] = 100
    global_max_cost_microusd: Annotated[int, Field(gt=0, le=5_000_000)] = 5_000_000
    audit_retention_days: Annotated[int, Field(ge=0, le=7)] = 7
    language: Literal["pl"] = "pl"

    @model_validator(mode="after")
    def enforce_foundation_safety(self) -> "Settings":
        if self.default_token_calls > self.global_max_calls:
            raise ValueError("Default token quota exceeds the global ceiling")
        if (self.fixed_cost_microusd is not None
                and self.fixed_cost_microusd > self.global_max_cost_microusd):
            raise ValueError("One reservation exceeds the configured budget")
        if self.environment == "production":
            if self.provider != "gemini":
                raise ValueError("Production requires the approved real provider")
            if not self.provider_api_key or not self.provider_api_key.get_secret_value().strip():
                raise ValueError("Production provider credential is missing")
            if not self.model or not self.model.strip():
                raise ValueError("Production model is missing")
            if self.profile_path.name == "candidate.example.yaml":
                raise ValueError("Synthetic profile is prohibited in production")
            if not self.profile_path.is_file() or not self.database_path.is_file():
                raise ValueError("Private profile or initialized database is missing")
            if any(value is None for value in (
                self.max_billable_input_tokens, self.max_billable_output_tokens,
                self.fixed_cost_microusd,
            )):
                raise ValueError("Billable bounds are missing")
            # Complete billing and restart authorization remain release gates.
            raise ValueError("Production startup is disabled through milestone M2B")
        if self.paid_calls_enabled is not False:
            raise ValueError("Paid calls are disabled")
        if self.provider == "gemini":
            self.require_gemini_demo()
        elif (self.gemini_free_tier_confirmed or self.gemini_synthetic_accounting_approved
              or self.gemini_profile != "synthetic" or self.gemini_candidate_data_authorized):
            raise ValueError("Gemini demo approvals require the Gemini provider")
        return self

    def require_gemini_demo(self) -> None:
        key = self.provider_api_key
        if (self.environment != "development" or self.provider != "gemini"
                or self.paid_calls_enabled is not False
                or self.gemini_free_tier_confirmed is not True
                or self.gemini_synthetic_accounting_approved is not True
                or self.gemini_profile not in ("synthetic", "candidate")
                or self.gemini_candidate_data_authorized is not (self.gemini_profile == "candidate")
                or self.model != GEMINI_MODEL or not isinstance(key, SecretStr)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,256}", key.get_secret_value())
                or self.fixed_cost_microusd != DEMO_RESERVATION_UNITS
                or self.max_billable_input_tokens != DEMO_INPUT_TOKEN_LIMIT
                or self.max_billable_output_tokens != DEMO_OUTPUT_TOKEN_LIMIT):
            raise ValueError("Gemini demonstration requirements are incomplete")


def revalidate_settings(settings: Settings) -> Settings:
    """Validate injected settings, including copies made without Pydantic validation."""
    return Settings.model_validate({name: getattr(settings, name) for name in Settings.model_fields})


def load_settings(*, env_file: Path | None = None) -> Settings:
    """Validate settings without logging raw values; opt in to an env file."""
    try:
        return Settings(_env_file=env_file)
    except (ValidationError, ValueError, OSError):
        raise ConfigurationError("Invalid or unavailable application configuration") from None
