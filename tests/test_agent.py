import asyncio


def test_fake_provider_is_deterministic_and_does_not_keep_prompt(fake_provider):
    first = asyncio.run(fake_provider.generate("synthetic-test-question"))
    first["claims"].append("mutation")
    second = asyncio.run(fake_provider.generate("another-question"))
    assert second == {"status": "unknown", "claims": []}
    assert fake_provider.calls == 2
    assert "synthetic-test-question" not in repr(fake_provider)


def test_synthetic_fixture_shape(synthetic_profile):
    assert synthetic_profile["language"] == "pl"
    assert synthetic_profile["source"]["url"].startswith("https://example.invalid/")
    ids = [record["id"] for record in synthetic_profile["records"]]
    assert len(ids) == len(set(ids)) == 2
