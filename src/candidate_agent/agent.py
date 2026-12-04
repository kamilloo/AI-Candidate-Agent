"""Local evidence loading and the offline provider fixture."""
import os
import stat
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import ValidationError
from yaml.events import AliasEvent

from .models import KnowledgeProfile

MAX_PROFILE_BYTES = 64 * 1024
_APPROVED_PROFILE_SHA256 = "95755738c26df18780863ef91abb0a77c99b864664fdf639056124e0cc758f9c"
_APPROVED_CV_URL = "https://kamilpietka.dev/assets/kamil-pietka-cv.pdf"
_APPROVED_CV_SHA256 = "c961962107aba3f091165d65782526350e8d57284491b1fb694ea075fafa73c0"
_APPROVED_CATEGORIES_BY_ID = {
    **{f"SUM-{i:03d}": "professional_summary" for i in range(1, 6)},
    "CON-002": "contact",
    "CON-003": "contact",
    **{f"EXP-{i:03d}": "professional_experience" for i in range(1, 19)},
    **{f"SKL-{i:03d}": "competency" for i in range(1, 5)},
    **{f"TEC-{i:03d}": "technology" for i in range(1, 6)},
    "TCH-001": "teaching",
    "TCH-002": "teaching",
    "CERT-001": "certification",
    "EDU-001": "education",
    "LANG-001": "language",
}


class ProfileError(RuntimeError):
    """Controlled error safe for owner diagnostics."""


class _ProfileLoader(yaml.SafeLoader):
    """Allow plain YAML data, with shallow nesting and unique string mapping keys."""

    _depth = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        if (self._depth >= 8 or isinstance(event, AliasEvent)
                or getattr(event, "anchor", None) is not None
                or getattr(event, "tag", None) is not None):
            raise yaml.YAMLError("Unsupported YAML construct")
        self._depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self._depth -= 1

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if key.tag != "tag:yaml.org,2002:str" or key.value in seen:
                raise yaml.YAMLError("Invalid or duplicate mapping key")
            seen.add(key.value)
        return super().construct_mapping(node, deep=deep)


def _read_profile(path: Path) -> bytes:
    try:
        # Inspect the opened file and avoid waiting for a writer on an accidental FIFO.
        with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise ProfileError("Profile must be a regular file")
            raw = file.read(MAX_PROFILE_BYTES + 1)
    except (OSError, ValueError):
        raise ProfileError("Profile is unavailable") from None
    if not raw or len(raw) > MAX_PROFILE_BYTES:
        raise ProfileError("Profile size is invalid")
    return raw


def _parse_profile(raw: bytes) -> KnowledgeProfile:
    try:
        return KnowledgeProfile.model_validate(yaml.load(raw.decode("utf-8"), Loader=_ProfileLoader))
    except (yaml.YAMLError, ValueError, ValidationError, RecursionError):
        raise ProfileError("Profile structure is invalid") from None


def load_profile(path: Path) -> KnowledgeProfile:
    """Load a structurally valid local development fixture without granting approval."""
    return _parse_profile(_read_profile(path))


def load_approved_profile(path: Path) -> KnowledgeProfile:
    """Verify the approved byte snapshot, CV provenance, and evidence inventory."""
    raw = _read_profile(path)
    if sha256(raw).hexdigest() != _APPROVED_PROFILE_SHA256:
        raise ProfileError("Profile fingerprint does not match the approved artifact")
    profile = _parse_profile(raw)
    if (profile.source.url != _APPROVED_CV_URL or profile.source.sha256 != _APPROVED_CV_SHA256
            or {record.id: record.category for record in profile.records}
            != _APPROVED_CATEGORIES_BY_ID):
        raise ProfileError("Profile does not match the approved source or evidence inventory")
    return profile


class Provider(Protocol):
    async def generate(self, prompt: str) -> dict[str, Any]: ...


@dataclass
class FakeProvider:
    """Deterministic injected fixture; never performs I/O or retains prompts."""

    response: dict[str, Any] = field(default_factory=lambda: {
        "status": "unknown", "claims": [],
    })
    calls: int = field(default=0, init=False)

    async def generate(self, prompt: str) -> dict[str, Any]:
        self.calls += 1
        return deepcopy(self.response)
