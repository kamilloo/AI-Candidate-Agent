"""Strict request, response and knowledge schemas."""
from uuid import UUID

from typing import Annotated, Literal

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, TypeAdapter, field_validator,
    model_validator,
)

EvidenceCategory = Literal[
    "professional_summary", "contact", "professional_experience", "competency",
    "technology", "teaching", "certification", "education", "language",
    "project", "candidate_declaration", "application",
]
_SOURCE_URL = TypeAdapter(HttpUrl)
_PROFILE_CONFIG = ConfigDict(strict=True, frozen=True, extra="forbid", hide_input_in_errors=True)


class ChatQuestion(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    message: Annotated[str, StringConstraints(max_length=500)]


class PrivacyRefusal(BaseModel):
    model_config = ConfigDict(frozen=True)
    status: Literal["privacy_restricted"] = "privacy_restricted"
    answer: str = (
        "Informacje prywatne dotyczące kandydata nie są udostępniane. "
        "Asystent odpowiada wyłącznie na pytania dotyczące jego profilu zawodowego."
    )
    evidence: tuple[()] = ()


class ProfileSource(BaseModel):
    model_config = _PROFILE_CONFIG

    type: Literal["cv"]
    url: str = Field(repr=False)
    sha256: Annotated[str, StringConstraints(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]

    @field_validator("url")
    @classmethod
    def secure_source_url(cls, value: str) -> str:
        parsed = _SOURCE_URL.validate_python(value)
        if (parsed.scheme != "https" or not value.startswith("https://")
                or parsed.username is not None or parsed.password is not None
                or any(char.isspace() or ord(char) < 32 for char in value)):
            raise ValueError("Invalid CV source URL")
        return value


class EvidenceRecord(BaseModel):
    model_config = _PROFILE_CONFIG

    id: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    category: EvidenceCategory
    text: Annotated[str, StringConstraints(min_length=1, max_length=1000)] = Field(repr=False)
    source_label: Annotated[str, StringConstraints(min_length=1, max_length=200)] = Field(repr=False)
    experience_type: Literal["commercial", "teaching"] | None = None
    source_type: Literal["cover_letter", "candidate_declaration", "application"] | None = None

    @field_validator("id", "text", "source_label")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Blank evidence field")
        return value

    @field_validator("experience_type", mode="before")
    @classmethod
    def classification_when_present(cls, value: object) -> object:
        if value is None:
            raise ValueError("Missing experience classification value")
        return value


class KnowledgeProfile(BaseModel):
    model_config = _PROFILE_CONFIG

    profile_version: Literal["0.3"]
    language: Literal["pl"]
    source: ProfileSource = Field(repr=False)
    records: Annotated[tuple[EvidenceRecord, ...], Field(min_length=1, max_length=100, repr=False)]

    @field_validator("records", mode="before")
    @classmethod
    def freeze_records(cls, value: object) -> tuple[object, ...]:
        if not isinstance(value, list):
            raise ValueError("Expected an evidence list")
        return tuple(value)

    @model_validator(mode="after")
    def check_evidence(self) -> "KnowledgeProfile":
        if len({record.id for record in self.records}) != len(self.records):
            raise ValueError("Duplicate evidence identifier")
        if sum(len(record.text) for record in self.records) > 20_000:
            raise ValueError("Evidence text exceeds profile limit")
        return self

    def lookup(self, evidence_id: str) -> EvidenceRecord | None:
        return next((record for record in self.records if record.id == evidence_id), None)


AnswerStatus = Literal["answered", "partially_answered", "unknown", "out_of_scope"]


class ModelResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    status: AnswerStatus
    answer: Annotated[str, StringConstraints(max_length=720)] = Field(repr=False)
    evidence_ids: Annotated[
        list[Annotated[str, StringConstraints(min_length=1, max_length=32)]],
        Field(max_length=3, repr=False),
    ]

    @model_validator(mode="after")
    def check_answer(self) -> "ModelResponse":
        substantive = self.status in ("answered", "partially_answered")
        if bool(self.evidence_ids) != substantive or (substantive and not self.answer.strip()):
            raise ValueError("Invalid status, answer and evidence combination")
        return self


class PublicEvidence(BaseModel):
    model_config = _PROFILE_CONFIG

    id: str
    source: str = Field(repr=False)


class ChatResponse(BaseModel):
    model_config = _PROFILE_CONFIG

    request_id: UUID
    status: AnswerStatus | Literal["privacy_restricted"]
    answer: str = Field(repr=False)
    evidence: tuple[PublicEvidence, ...]


class AccessResponse(BaseModel):
    model_config = _PROFILE_CONFIG

    request_id: UUID
    expires_at: AwareDatetime
    max_queries: int
    remaining_queries: int


class HealthResponse(BaseModel):
    model_config = _PROFILE_CONFIG

    status: Literal["ok"] = "ok"


ErrorCode = Literal[
    "invalid_credential", "credential_expired", "insufficient_scope", "body_too_large",
    "unsupported_media_type", "invalid_question", "rate_limited", "credential_quota_exhausted",
    "global_call_limit", "cost_limit", "invalid_provider_response", "service_unavailable",
    "request_timeout", "not_found", "method_not_allowed",
]
RecoveryAction = Literal["request_new_token", "retry_later", "contact_owner"]


class ErrorDetail(BaseModel):
    model_config = _PROFILE_CONFIG

    code: ErrorCode
    message: str
    recovery_action: RecoveryAction | None = None


class ErrorResponse(BaseModel):
    model_config = _PROFILE_CONFIG

    request_id: UUID
    error: ErrorDetail
