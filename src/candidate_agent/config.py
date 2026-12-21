"""Validated non-public settings. No configuration is loaded at import time."""
import re
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

GEMINI_MODEL = "gemini-3.1-flash-lite"
DEMO_QUESTION = "Co opisuje fikcyjny profil testowy?"
DEMO_RESERVATION_UNITS = 50_000
DEMO_INPUT_TOKEN_LIMIT = 16_384
DEMO_OUTPUT_TOKEN_LIMIT = 1_000
PAID_RESERVATION_MICROUSD = 500_000
PAID_BUDGET_MICROUSD = 5_000_000
PAID_MAX_ATTEMPTS = 8
EVALUATION_RESERVATION_MICROUSD = 20_000
EVALUATION_BUDGET_MICROUSD = 4_000_000
EVALUATION_MAX_ATTEMPTS = 200
PAID_HOST = "ai-candidate-agent.kamilpietka.dev"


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
    gemini_release: Literal["disabled", "paid_candidate_standard", "paid_candidate_evaluation"] = "disabled"
    gemini_free_tier_confirmed: bool = False
    gemini_synthetic_accounting_approved: bool = False
    gemini_profile: Literal["synthetic", "candidate"] = "synthetic"
    gemini_candidate_data_authorized: bool = False
    caddy_peer_ip: IPv4Address | None = None
    database_path: Path = Path("private/agent.db")
    profile_path: Path = Path("data/candidate.example.yaml")
    supplement_path: Path | None = None
    supplement_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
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
    token_valid_days: Annotated[int, Field(gt=0, le=21)] = 7
    default_token_calls: Annotated[int, Field(gt=0, le=EVALUATION_MAX_ATTEMPTS)] = 50
    global_max_calls: Annotated[int, Field(gt=0, le=100)] = 100
    global_max_cost_microusd: Annotated[int, Field(gt=0, le=5_000_000)] = 5_000_000
    audit_retention_days: Annotated[int, Field(ge=0, le=7)] = 7
    language: Literal["pl"] = "pl"

    @model_validator(mode="after")
    def enforce_foundation_safety(self) -> "Settings":
        if self.default_token_calls > self.credential_ceiling:
            raise ValueError("Default token quota exceeds the global ceiling")
        if self.token_valid_days > self.max_token_valid_days:
            raise ValueError("Default token validity exceeds the release ceiling")
        if ((self.supplement_path is None) != (self.supplement_sha256 is None)
                or (self.supplement_path is not None and not self.evaluation_release)):
            raise ValueError("Supplement requires the evaluation release and an approved fingerprint")
        if (self.fixed_cost_microusd is not None
                and self.fixed_cost_microusd > self.global_max_cost_microusd):
            raise ValueError("One reservation exceeds the configured budget")
        if self.environment == "production" or self.paid_calls_enabled or self.paid_release:
            self.require_paid_release()
        elif self.caddy_peer_ip is not None:
            raise ValueError("Trusted ingress requires the paid release")
        elif self.provider == "gemini":
            self.require_gemini_demo()
        elif (self.gemini_free_tier_confirmed or self.gemini_synthetic_accounting_approved
              or self.gemini_profile != "synthetic" or self.gemini_candidate_data_authorized):
            raise ValueError("Gemini demo approvals require the Gemini provider")
        return self

    @property
    def paid_release(self) -> bool:
        return self.gemini_release in ("paid_candidate_standard", "paid_candidate_evaluation")

    @property
    def evaluation_release(self) -> bool:
        return self.gemini_release == "paid_candidate_evaluation"

    @property
    def paid_policy(self) -> tuple[int, int, int]:
        if self.evaluation_release:
            return EVALUATION_MAX_ATTEMPTS, EVALUATION_RESERVATION_MICROUSD, EVALUATION_BUDGET_MICROUSD
        return PAID_MAX_ATTEMPTS, PAID_RESERVATION_MICROUSD, PAID_BUDGET_MICROUSD

    @property
    def credential_ceiling(self) -> int:
        if self.evaluation_release:
            return EVALUATION_MAX_ATTEMPTS
        return 50 if self.paid_release else self.global_max_calls

    @property
    def max_token_valid_days(self) -> int:
        return 21 if self.evaluation_release else 7

    @property
    def rate_limits(self) -> tuple[int, int]:
        """Effective chat and access limits, respectively."""
        return (12, 30) if self.evaluation_release else (self.chat_rate_per_minute, self.access_rate_per_minute)

    def require_paid_release(self) -> None:
        key = self.provider_api_key
        if (not self.paid_release or self.environment != "production" or self.provider != "gemini"
                or self.paid_calls_enabled is not True or self.gemini_profile != "candidate"
                or self.gemini_candidate_data_authorized is not True
                or self.gemini_free_tier_confirmed or self.gemini_synthetic_accounting_approved
                or self.model != GEMINI_MODEL or not isinstance(key, SecretStr)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,256}", key.get_secret_value())
                or self.profile_path.name == "candidate.example.yaml"
                or self.fixed_cost_microusd != self.paid_policy[1]
                or self.global_max_cost_microusd != PAID_BUDGET_MICROUSD
                or self.global_max_calls != 100 or not 1 <= self.default_token_calls <= self.credential_ceiling
                or self.max_billable_input_tokens != DEMO_INPUT_TOKEN_LIMIT
                or self.max_billable_output_tokens != DEMO_OUTPUT_TOKEN_LIMIT
                or not isinstance(self.caddy_peer_ip, IPv4Address)
                or not any(self.caddy_peer_ip in IPv4Network(network)
                           for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))):
            raise ValueError("Paid candidate release requirements are incomplete")

    def require_gemini_demo(self) -> None:
        key = self.provider_api_key
        if (self.environment != "development" or self.provider != "gemini"
                or self.paid_calls_enabled is not False
                or self.gemini_release != "disabled"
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
