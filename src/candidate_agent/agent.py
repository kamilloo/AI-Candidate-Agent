"""Offline provider fixture. Real LLM integration is explicitly deferred to M2B."""
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Protocol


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
