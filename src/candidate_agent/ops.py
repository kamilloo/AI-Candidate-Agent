"""Offline owner administration for a private SQLite ledger."""
import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from .config import ConfigurationError, load_settings
from .observability import configure_logging
from .security import ControlError
from .storage import Storage


def _closure_ms(value: str) -> int:
    try:
        closure = datetime.fromisoformat(value)
        if closure.utcoffset() != timedelta(0) or "T" not in value:
            raise ValueError
        elapsed = closure - datetime(1970, 1, 1, tzinfo=timezone.utc)
        return elapsed // timedelta(milliseconds=1)
    except (ValueError, OverflowError):
        raise argparse.ArgumentTypeError("Use a UTC ISO 8601 timestamp") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db")
    issue = commands.add_parser("create-token")
    issue.add_argument("--valid-days", type=int)
    issue.add_argument("--max-calls", type=int)
    commands.add_parser("list-tokens")
    revoke = commands.add_parser("revoke-token")
    revoke.add_argument("--id", required=True)
    purge = commands.add_parser("purge-audit")
    purge.add_argument("--evaluation-closed-at", type=_closure_ms, required=True)
    args = parser.parse_args(argv)
    configure_logging()
    try:
        settings = load_settings()
        if args.command == "init-db":
            Storage.initialize(settings)
            return 0
        storage = Storage(settings)
        if args.command == "create-token":
            issued = storage.create_token(valid_days=args.valid_days, max_calls=args.max_calls)
            print(json.dumps({**asdict(issued.credential), "token": issued.token}))
        elif args.command == "list-tokens":
            print(json.dumps([asdict(item) for item in storage.list_tokens()]))
        elif args.command == "revoke-token":
            storage.revoke_token(args.id)
        elif args.command == "purge-audit":
            print(json.dumps({"purged": storage.purge_audit(args.evaluation_closed_at)}))
    except (ControlError, ConfigurationError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
