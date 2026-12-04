# Local development

## M0 baseline and M1 scope

M0 was approved and merged through PR #1 at `065ce80067a0df2e283f987876e0a812ad4e36f3`. Dependency installation, `pip check`, package build and offline smoke verification passed during that review. The M0 suite was rerun from a local export of that commit, with 29 passed and zero skipped.

M1 adds offline credentials and token administration, strict question validation and privacy screening, SQLite rate limits and permanent reservations, protected audit and structured events. The approved requirements v1.4, designs v0.4 and plan v0.3 remain authoritative. Production startup and paid calls are disabled through M1.

## Setup and verification

Use Python 3.12 or 3.13 with SQLite 3.37 or later for strict tables. M1 verification used Python 3.13.18 and SQLite 3.54.1. Initialization and startup explicitly reject older SQLite runtimes.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q -rs
python -m pip check
python -m pip wheel --no-deps . --wheel-dir dist
```

All ordinary tests use synthetic data and the fake provider. Keep the real CV, approved private profile, database and secrets outside Git. Settings use the `ACA_` prefix. Local dotenv files are opt-in through `load_settings(env_file=Path('.env'))`. Process environment variables take precedence.

M1 verification built the source distribution and wheel with the cached build dependencies, installed the wheel in a temporary directory, read the packaged `schema.sql` through `importlib.resources`, and initialized and reopened a disposable ledger from that installed package. `pip check` reported no broken requirements.

The full M0 + M1 suite passed with 127 tests, zero failures, and zero skipped. It reported one upstream Starlette/AnyIO `BlockingPortal` deprecation warning. The sandboxed M0 TestClient case stalled, and the complete suite passed with the sandbox lifted. An initial focused M1 run exposed two defects, a missed Polish inflection and a CLI test that parsed an earlier log event as command output. Both were corrected before the final run.

M1.1 verification passed 159 tests, 32 more than M1, with zero failures and zero skipped. The same upstream deprecation warning remains. Dependency check, wheel and source builds, and installed-schema checks passed. The installed wheel initialized all five STRICT tables on SQLite 3.54.1. A separate fresh-process smoke check confirmed that a marker blocked reservations after a SQLite stop-write failure and that owner recovery persisted the stop without changing accounting.

The closure fields change the pre-release ledger schema. Startup rejects the older M1 schema. Use the corrected schema for a new disposable test ledger. Preserve any existing ledger and obtain an approved preservation plan before using it with this version.

| Implementation-plan acceptance criteria | M1 component verification |
|---|---|
| AC-03/04, AC-12 | Credential validity and scope, revocation between admission and reservation, independent rolling windows and lifetime exhaustion (SEC-01/02/05/07/10). |
| AC-13/14/15 | Synthetic call and cost ceilings, one winning concurrent reservation at each final boundary, atomic rollback, persistent accounting, stop and finalization outcomes (COST-01/02/05–08). The actual provider deadline and verified billable bounds remain later gates. |
| AC-16 | Schema, normalization and byte and character limits, recognizable input rejection and allowed technical identifiers (SEC-08, DATA-07). Streaming body enforcement and HTTP errors belong to M3. |
| AC-17 | Safe error finalization accepts a controlled outcome and stores no raw output. Actual provider schema, evidence validation and safe browser rendering remain later gates (SEC-11). |
| AC-21/22 | Metadata-only operational logs, hashed credentials, audit correlation, retention and purge (PRIV-05/06, OBS-01–06). Credential transfer, HTTPS, browser handling and deployed access controls remain later gates (SEC-06/09). |
| AC-25/26 | Fixed backend privacy refusal, unchanged provider budgets, no transcript or attempt, and allowed professional questions (PRIV-08–12). Full HTTP and live acceptance remain later gates. |

Prompt and provider controls for SEC-03/04/12 and COST-03/04 remain M2B work. The original demonstration examples require the M3/M4 interfaces and are scheduled for M5 regression testing.

## Offline owner CLI

For a disposable local ledger, set an explicit **synthetic** reservation amount. The following amount has no connection to provider pricing.

```sh
umask 077
mkdir -p private
export ACA_DATABASE_PATH=private/m1-dev.db
export ACA_FIXED_COST_MICROUSD=50000
python -m candidate_agent.ops init-db
python -m candidate_agent.ops create-token --valid-days 7 --max-calls 50
python -m candidate_agent.ops list-tokens
python -m candidate_agent.ops revoke-token --id '<credential-uuid>'
python -m candidate_agent.ops purge-audit --evaluation-closed-at '<actual-UTC-ISO8601-timestamp>'
```

Run the commands from a protected owner terminal. `create-token` prints the bearer once. Transfer it using a separately authenticated secure channel and keep the output out of saved terminal logs. Listings show metadata only. Initialization fails if the database path exists. The schema, limits, and cost are fixed for the ledger. Open the database for offline inspection using `sqlite3 -readonly "$ACA_DATABASE_PATH"`. Keep the parent directory and all SQLite files owner-protected on a durable local volume.

Run `purge-audit` at evaluation closure with the actual UTC timestamp, then again by the recorded deadline. The first successful closure transaction blocks authenticated chat, access-status admissions, reservations, and new token issuance. Closure and its deadline live in the budget row and survive transcript deletion. A later invocation can shorten the deadline and cannot extend it or reopen the evaluation. If cleanup fails after closure, fix the storage issue and rerun the same command with the actual closure timestamp. Include controlled backups in the same deadline. SQLite row deletion can leave old pages, WAL content or backups. Use encrypted storage and an appropriate disposal policy. Credentials, attempt rows and committed accounting survive transcript removal.

## M1 component boundaries

- `Storage.prepare_chat` is the only supported pre-provider entry point. It authenticates and admits the request, validates the body, screens privacy, sanitizes the question, then commits the reservation and pending audit. Only a returned `PreparedChat` permits dispatch. Chat and access status have independent rolling buckets of up to five admissions per 60 seconds per credential. The access-status limit is an engineering constraint.
- Refusal tests verify the admitted rate event and safe operational metadata, with no attempt, transcript or usage. Provider invocation assertions for the actual application are an M2B/M3 integration acceptance gate.
- Successful audit finalization accepts only trusted output from the future M2B evidence and privacy validation pipeline. The caller must wait for finalization to commit before delivering success. M2B integration must prove that rejected provider payloads never reach successful finalization. A failed write preserves the reservation. Pending attempts remain consumed across restart.
- Privacy screening, input rejection and audit redaction are best effort. M3 owns HTTP body streaming, deadline integration, error mapping and request correlation on controlled errors. The M0 review also flagged framework and server access-log hygiene for M3. Verify that access and error logs omit credentials, query strings and payloads.

## Billing-stop recovery

A detected bound violation marks the ledger stopped in all current-process storage instances, creates and syncs an empty `<ledger>.billing-stop` marker beside the database, and attempts to persist the SQLite stop flag. Either durable record blocks new reservations across restart. Keep the marker and SQLite files together on the protected local volume. A failed write to both durable locations leaves only the in-process block. Before paid mode can be enabled in a later milestone, the worker must fail closed on that error, and any paid restart must require explicit owner reauthorization. The dispatch integration must honor the stop for work already prepared and cancel outstanding work where possible. Paid startup and calls remain disabled in M1.

For owner recovery, keep the service offline, restore database and directory writability, and record the stop against the original ledger using its existing private settings.

```sh
python - <<'PYRECOVERY'
from candidate_agent.config import load_settings
from candidate_agent.storage import Storage

Storage(load_settings()).stop_for_bound_violation()
PYRECOVERY
sqlite3 -readonly "$ACA_DATABASE_PATH" 'SELECT stopped FROM budget WHERE id=1;'
```

A successful query returns `1`. Recovery records the stop for inspection and preserves every reservation. Keep the marker and ledger intact. Any future paid reactivation requires separate approval and a verified billing bound.

## Owner-verified VPS preflight

The existing host runs Ubuntu 22.04 LTS with Python 3.10.12, one vCPU, 971 MiB RAM (approximately 476 MiB available at inspection), and 11 GB available disk space. Docker 29.8.2 and Docker Compose v5.6.0 are installed. Caddy runs in Docker and publishes ports 80 and 443.

The candidate agent should join an appropriate shared proxy network without publishing a host port. Keep the Portfolio and Vouchers services unaffected. The actual proxy network name, runtime resource consumption, persistent storage permissions, DNS and TLS remain pending. A Python 3.12 slim image, one Uvicorn worker, 256 MiB memory limit and 0.5 CPU limit remain proposed pending runtime verification.

Before deployment, verify durable local storage, private read-only YAML and secret injection, outbound provider HTTPS, Cloudflare DNS and validated origin TLS, and proxy timeouts above the 60-second app deadline. Follow the operational runbook in `IMPLEMENTATION_PLAN.md` during M6.

## Paid-provider release gate

Research candidate (not selected or enabled): `gemini-3.1-flash-lite`. Google publishes text input $0.25 and output including thinking $1.50 per million tokens for standard paid requests, and model limits of 1,048,576 input and 65,536 output tokens. Sources reviewed 2026-12-04: [model](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite), [pricing](https://ai.google.dev/gemini-api/docs/pricing), [SDK](https://googleapis.github.io/python-genai/).

The advertised context limits are not the proposed application billing caps. As an illustrative conditional calculation, 16,384 billable input tokens and 1,000 total billable output tokens would cost 5,596 micro-USD per request at those rates, or $0.5596 for 100 attempts, assuming no additional charges. These bounds have NOT been established for the final request or endpoint. Do not write this illustrative amount into the production budget. M2B must verify model availability, full request token bounds (including system instructions and schema), thinking/output limits, all additional charges, one-attempt SDK behavior, provider privacy/retention terms and applicable current pricing. Do not perform live calls without owner authorization and the persistent M1 controls. Keep paid mode disabled if any bound is not defensible.
