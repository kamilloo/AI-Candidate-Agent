"""Validated non-public settings. No configuration is loaded at import time."""
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
            # M1/M2 must replace this explicit stage gate only after the actual
            # ledger, provider, profile and cost controls are implemented and tested.
            raise ValueError("Production startup is disabled through milestone M1")
        if self.provider != "fake" or self.paid_calls_enabled:
            raise ValueError("Through M1, only the offline fake provider is permitted")
        return self


def load_settings(*, env_file: Path | None = None) -> Settings:
    """Validate settings without logging raw values; opt in to an env file."""
    try:
        return Settings(_env_file=env_file)
    except (ValidationError, ValueError, OSError):
        raise ConfigurationError("Invalid or unavailable application configuration") from None
