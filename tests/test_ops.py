import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from candidate_agent.config import load_settings
from candidate_agent.ops import main
from candidate_agent.security import ControlError, token_digest
from candidate_agent.storage import Storage


def test_offline_lifecycle_never_resets_global_ledger(tmp_path, monkeypatch, capsys):
    path = tmp_path / "cli.db"
    monkeypatch.setenv("ACA_DATABASE_PATH", str(path))
    monkeypatch.setenv("ACA_FIXED_COST_MICROUSD", "123")
    assert main(["init-db"]) == 0
    assert main(["create-token", "--valid-days", "1", "--max-calls", "1"]) == 0
    issued = json.loads(capsys.readouterr().out)
    token = issued["token"]
    storage = Storage(load_settings())
    storage.reserve(token, str(uuid4()), "Synthetic question")
    capsys.readouterr()
    assert main(["list-tokens"]) == 0
    output = capsys.readouterr().out
    assert token not in output and token_digest(token) not in output
    assert json.loads(output)[0]["queries_used"] == 1
    assert main(["init-db"]) == 1
    assert "database_already_exists" in capsys.readouterr().err
    assert main(["revoke-token", "--id", issued["id"]]) == 0
    with pytest.raises(ControlError, match="invalid_credential"):
        storage.authenticate(token)
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert main(["purge-audit", "--evaluation-closed-at", future]) == 1
    assert "future_evaluation_closure" in capsys.readouterr().err
    closure = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    assert main(["purge-audit", "--evaluation-closed-at", closure]) == 0
    assert json.loads(capsys.readouterr().out)["purged"] == 1
    assert main(["create-token"]) == 0
    replacement = json.loads(capsys.readouterr().out)
    assert replacement["id"] != issued["id"]
    assert replacement["queries_used"] == 0
    assert sorted(item.queries_used for item in Storage(load_settings()).list_tokens()) == [0, 1]
