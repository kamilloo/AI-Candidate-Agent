"""Strict request, response and knowledge schemas."""
from typing import Annotated, Literal

from pydantic import (
    BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, TypeAdapter, field_validator,
    model_validator,
)

EvidenceCategory = Literal[
    "professional_summary", "contact", "professional_experience", "competency",
    "technology", "teaching", "certification", "education", "language",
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


class ModelClaim(BaseModel):
    model_config = _PROFILE_CONFIG

    text: Annotated[str, StringConstraints(min_length=1, max_length=240)] = Field(repr=False)
    evidence_id: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    quote: Annotated[str, StringConstraints(min_length=1, max_length=200)] = Field(repr=False)


class ModelAnswer(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    status: AnswerStatus
    claims: Annotated[list[ModelClaim], Field(max_length=3, repr=False)]

    @model_validator(mode="after")
    def check_claims(self) -> "ModelAnswer":
        if bool(self.claims) != (self.status in ("answered", "partially_answered")):
            raise ValueError("Invalid status and claim combination")
        return self


class PublicEvidence(BaseModel):
    model_config = _PROFILE_CONFIG

    id: str
    source: str = Field(repr=False)
