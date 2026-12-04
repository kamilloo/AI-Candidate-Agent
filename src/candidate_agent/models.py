"""Strict request and backend-only response shapes for the offline controls."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints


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
