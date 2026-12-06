import asyncio
import sys
from hashlib import sha256

import pytest
import yaml
from pydantic import ValidationError

from candidate_agent import agent
from candidate_agent.agent import MAX_PROFILE_BYTES, ProfileError, load_approved_profile, load_profile
from candidate_agent.config import Settings


def test_fake_provider_is_deterministic_and_does_not_keep_prompt(fake_provider):
    first = asyncio.run(fake_provider.generate("synthetic-test-question"))
    first["evidence_ids"].append("mutation")
    second = asyncio.run(fake_provider.generate("another-question"))
    assert second == {"status": "unknown", "answer": "", "evidence_ids": []}
    assert fake_provider.calls == 2
    assert "synthetic-test-question" not in repr(fake_provider)


def test_synthetic_fixture_shape(synthetic_profile):
    assert synthetic_profile["language"] == "pl"
    assert synthetic_profile["source"]["url"].startswith("https://example.invalid/")
    ids = [record["id"] for record in synthetic_profile["records"]]
    assert len(ids) == len(set(ids)) == 2


@pytest.fixture
def write_profile(tmp_path):
    path = tmp_path / "synthetic.yaml"

    def write(profile):
        path.write_text(yaml.safe_dump(profile, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return path

    return write


def test_example_fixture_loads_in_order_as_immutable_evidence(synthetic_profile):
    profile = load_profile(Settings().profile_path)
    assert profile.profile_version == "0.3"
    assert profile.language == "pl"
    assert profile.source.url == synthetic_profile["source"]["url"]
    assert isinstance(profile.records, tuple)
    assert [record.id for record in profile.records] == ["SUM-001", "TEC-001"]
    record = profile.lookup("SUM-001")
    assert record is profile.records[0]
    assert record.text == synthetic_profile["records"][0]["text"]
    assert record.source_label == synthetic_profile["records"][0]["source_label"]
    assert record.experience_type is None
    assert profile.lookup("unknown") is None
    with pytest.raises(ValidationError):
        record.text = "replacement"
    with pytest.raises(ValidationError):
        profile.records = ()


def test_loader_preserves_evidence_and_explicit_classification(synthetic_profile, write_profile):
    expected = "   Fikcyjna treść z odstępami.\nDruga linia.  "
    synthetic_profile["records"][0].update(text=expected, experience_type="commercial")
    synthetic_profile["records"][1]["experience_type"] = "teaching"
    profile = load_profile(write_profile(synthetic_profile))
    assert profile.records[0].text == expected
    assert [record.experience_type for record in profile.records] == ["commercial", "teaching"]
    assert expected not in repr(profile.records[0])


def test_missing_and_unreadable_profile_have_safe_errors(tmp_path, monkeypatch):
    path = tmp_path / "synthetic-private-path"
    with pytest.raises(ProfileError, match="^Profile is unavailable$"):
        load_profile(path)
    path.write_text("synthetic-content", encoding="utf-8")

    def denied(*args):
        raise PermissionError("synthetic-file-and-secret")

    monkeypatch.setattr(agent.os, "open", denied)
    with pytest.raises(ProfileError, match="^Profile is unavailable$") as exc:
        load_profile(path)
    assert str(path) not in str(exc.value)
    assert "synthetic-file-and-secret" not in str(exc.value)


@pytest.mark.parametrize("data", [
    b"", b"# empty document\n", b"records: [\n", b"\xff", b"---\n{}\n---\n{}",
    b"!!python/object:synthetic.Test {}", b"\nsource: {type: cv, type: cv}\n",
    b"language: pl\nlanguage: pl\n", b"a: &ref test\nb: *ref", b"a: &unused text",
    b"<<: {type: cv}", b"? [1, 2]\n: value", b"a: " + b"[" * 30 + b"]" * 30,
])
def test_invalid_or_unsupported_yaml(data, tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_bytes(data)
    with pytest.raises(ProfileError, match=r"^Profile (size|structure) is invalid$"):
        load_profile(path)


@pytest.mark.parametrize(("section", "key", "value"), [
    ("profile", "unknown", "synthetic-secret"),
    ("profile", "profile_version", "0.4"),
    ("profile", "profile_version", 0.3),
    ("profile", "language", "en"),
    ("profile", "records", {}),
    ("profile", "records", []),
    ("source", "extra", "synthetic-secret"),
    ("source", "type", "other"),
    ("source", "sha256", "z" * 64),
    ("source", "sha256", 0),
    ("source", "url", "example.invalid"),
    ("source", "url", "https://test:synthetic-secret@example.invalid/cv"),
    ("record", "unexpected", "synthetic-secret"),
    ("record", "id", 1),
    ("record", "id", "   "),
    ("record", "category", "invented"),
    ("record", "experience_type", "personal"),
    ("record", "experience_type", None),
    ("record", "text", True),
    ("record", "text", " "),
    ("record", "source_label", ["synthetic-secret"]),
])
def test_strict_schema_rejects_bad_fields(section, key, value, synthetic_profile, write_profile, capsys):
    target = {"profile": synthetic_profile, "source": synthetic_profile["source"],
              "record": synthetic_profile["records"][0]}[section]
    target[key] = value
    with pytest.raises(ProfileError, match="^Profile structure is invalid$") as exc:
        load_profile(write_profile(synthetic_profile))
    assert "synthetic-secret" not in str(exc.value)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("field", ["text", "source_label"])
def test_missing_required_evidence_field(field, synthetic_profile, write_profile):
    del synthetic_profile["records"][0][field]
    with pytest.raises(ProfileError, match="structure"):
        load_profile(write_profile(synthetic_profile))


def test_duplicate_ids_rejected(synthetic_profile, write_profile):
    synthetic_profile["records"][1]["id"] = synthetic_profile["records"][0]["id"]
    with pytest.raises(ProfileError, match="structure"):
        load_profile(write_profile(synthetic_profile))


@pytest.mark.parametrize(("field", "limit"), [("id", 32), ("text", 1000), ("source_label", 200)])
def test_exact_record_field_boundary(field, limit, synthetic_profile, write_profile):
    synthetic_profile["records"][0][field] = "ą" * limit
    assert getattr(load_profile(write_profile(synthetic_profile)).records[0], field) == "ą" * limit
    synthetic_profile["records"][0][field] += "ą"
    with pytest.raises(ProfileError, match="structure"):
        load_profile(write_profile(synthetic_profile))


def test_exact_file_size_boundary(synthetic_profile, write_profile):
    path = write_profile(synthetic_profile)
    raw = path.read_bytes()
    padded = raw + b"#" + b"x" * (MAX_PROFILE_BYTES - len(raw) - 1)
    path.write_bytes(padded)
    assert len(load_profile(path).records) == 2
    path.write_bytes(padded + b"x")
    with pytest.raises(ProfileError, match="size"):
        load_profile(path)


def synthetic_records(example, count, text_length):
    return [dict(example, id=f"synthetic-{i}", text="a" * text_length) for i in range(count)]


@pytest.mark.parametrize(("count", "length"), [(101, 10), (100, 201)])
def test_profile_aggregate_bounds(count, length, synthetic_profile, write_profile):
    example = synthetic_profile["records"][0]
    synthetic_profile["records"] = synthetic_records(example, 100, 200)
    assert len(load_profile(write_profile(synthetic_profile)).records) == 100
    synthetic_profile["records"] = synthetic_records(example, count, length)
    with pytest.raises(ProfileError, match="structure"):
        load_profile(write_profile(synthetic_profile))


def test_real_approval_rejects_fictional_fixture():
    with pytest.raises(ProfileError, match="fingerprint"):
        load_approved_profile(Settings().profile_path)


@pytest.fixture
def approved_fixture(synthetic_profile, monkeypatch):
    example = synthetic_profile["records"][0]
    synthetic_profile["records"] = [
        dict(example, id=evidence_id, category=category)
        for evidence_id, category in sorted(agent._APPROVED_CATEGORIES_BY_ID.items())
    ]
    monkeypatch.setattr(agent, "_APPROVED_CV_URL", synthetic_profile["source"]["url"])
    monkeypatch.setattr(agent, "_APPROVED_CV_SHA256", synthetic_profile["source"]["sha256"])
    return synthetic_profile


def test_approval_verifies_exact_snapshot(approved_fixture, write_profile, monkeypatch):
    path = write_profile(approved_fixture)
    raw = path.read_bytes()
    monkeypatch.setattr(agent, "_APPROVED_PROFILE_SHA256", sha256(raw).hexdigest())
    profile = load_approved_profile(path)
    assert len(profile.records) == 39
    assert profile.lookup("CON-002") is not None
    assert profile.lookup("CON-001") is None
    path.write_bytes(raw + b"# changed bytes\n")
    with pytest.raises(ProfileError, match="fingerprint"):
        load_approved_profile(path)


@pytest.mark.parametrize("changed", ["url", "sha256", "inventory", "count"])
def test_approval_checks_metadata_and_inventory_even_with_matching_hash(
    changed, approved_fixture, write_profile, monkeypatch,
):
    if changed == "url":
        approved_fixture["source"]["url"] = "https://example.invalid/other.pdf"
    elif changed == "sha256":
        approved_fixture["source"]["sha256"] = "1" * 64
    elif changed == "inventory":
        approved_fixture["records"][0]["id"] = "SYN-001"
    else:
        approved_fixture["records"].pop()
    path = write_profile(approved_fixture)
    monkeypatch.setattr(agent, "_APPROVED_PROFILE_SHA256", sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ProfileError, match="approved source or evidence inventory"):
        load_approved_profile(path)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux FIFO behavior")
def test_fifo_is_rejected_without_waiting_for_a_writer(tmp_path):
    path = tmp_path / "profile.fifo"
    agent.os.mkfifo(path)
    with pytest.raises(ProfileError, match="regular file"):
        load_profile(path)
