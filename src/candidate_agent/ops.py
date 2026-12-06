"""Offline owner administration for a private SQLite ledger."""
import argparse
import json
import os
import stat
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import DEMO_RESERVATION_UNITS, ConfigurationError, Settings, load_settings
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


def _legacy_settings(settings: Settings) -> Settings:
    if not settings.paid_release:
        return settings
    fields = settings.model_dump()
    fields.update(
        environment="development", provider="fake", paid_calls_enabled=False, gemini_release="disabled",
        gemini_profile="synthetic", gemini_candidate_data_authorized=False, caddy_peer_ip=None,
        fixed_cost_microusd=DEMO_RESERVATION_UNITS, model=None, provider_api_key=None,
    )
    return Settings.model_validate(fields)


def _serve_paid(settings: Settings, path: Path) -> int:
    from uvicorn import Config, Server

    from .app import create_app

    if not settings.paid_release:
        raise ControlError("paid_startup_blocked")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as nonce_file:
        info = os.fstat(nonce_file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ControlError("paid_startup_blocked")
        nonce = nonce_file.read(45).decode("ascii").removesuffix("\n")
    # SQLite consumption remains authoritative even if this file is copied.
    server = Server(Config(create_app(settings=settings, paid_startup_nonce=nonce),
                           host="0.0.0.0", port=8000, workers=1, proxy_headers=False,
                           access_log=False, lifespan="on", timeout_graceful_shutdown=65))
    server.run()
    return 0 if server.started else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db")
    inspect_ledger = commands.add_parser("inspect-ledger")
    inspect_ledger.add_argument("--legacy", action="store_true")
    transition = commands.add_parser("transition-paid")
    transition.add_argument("--expected-calls", type=int, required=True)
    transition.add_argument("--expected-synthetic-units", type=int, required=True)
    evaluation = commands.add_parser("transition-evaluation")
    evaluation.add_argument("--expected-ledger-id", required=True)
    evaluation.add_argument("--expected-calls", type=int, required=True)
    evaluation.add_argument("--expected-paid-calls", type=int, required=True)
    authorize = commands.add_parser("authorize-paid-start")
    authorize.add_argument("--active-paid-billing", action="store_true", required=True)
    authorize.add_argument("--prepaid-usd-5", action="store_true", required=True)
    authorize.add_argument("--automatic-reload-disabled", action="store_true", required=True)
    authorize.add_argument("--project-cap-usd-5", action="store_true", required=True)
    authorize.add_argument("--output", type=Path, required=True)
    serve = commands.add_parser("serve-paid")
    serve.add_argument("--authorization-file", type=Path, required=True)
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
        if args.command == "serve-paid":
            return _serve_paid(settings, args.authorization_file)
        if args.command == "transition-paid":
            if not settings.paid_release:
                raise ControlError("invalid_transition_mode")
            Storage(_legacy_settings(settings)).transition_to_paid(
                expected_calls=args.expected_calls, expected_units=args.expected_synthetic_units,
            )
            return 0
        if args.command == "inspect-ledger" and args.legacy:
            settings = _legacy_settings(settings)
        if args.command == "transition-evaluation" and (
            not settings.paid_release or settings.evaluation_release
        ):
            raise ControlError("invalid_transition_mode")
        storage = Storage(settings)
        if args.command == "transition-evaluation":
            storage.transition_to_evaluation(
                expected_ledger_id=args.expected_ledger_id, expected_calls=args.expected_calls,
                expected_paid_calls=args.expected_paid_calls,
            )
        elif args.command == "inspect-ledger":
            print(json.dumps(storage.accounting_summary()))
        elif args.command == "authorize-paid-start":
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "w", encoding="ascii") as output:
                    nonce = storage.authorize_paid_start(billing_attested=all((
                        args.active_paid_billing, args.prepaid_usd_5,
                        args.automatic_reload_disabled, args.project_cap_usd_5,
                    )))
                    output.write(nonce + "\n")
            except BaseException:
                args.output.unlink(missing_ok=True)
                raise
        elif args.command == "create-token":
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
    except (OSError, UnicodeError):
        print("Private startup authorization file unavailable", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
