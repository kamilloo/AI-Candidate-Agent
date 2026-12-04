import os
from pathlib import Path

import pytest
import yaml

from candidate_agent.agent import FakeProvider


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """Ordinary tests must not inherit deployment or paid-provider settings."""
    for key in list(os.environ):
        if key.upper().startswith("ACA_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture
def fake_provider():
    return FakeProvider()


@pytest.fixture
def synthetic_profile():
    path = Path(__file__).resolve().parents[1] / "data/candidate.example.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))
