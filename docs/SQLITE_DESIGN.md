# SQLite Data Model & Budget Enforcement

Version 0.4 | Approved MVP baseline | Trace: SEC-01/02/10, COST-01–08, PRIV-05/06/08–12, OBS-01–06

## Storage decision
Use Python sqlite3 and a durable local volume, one DB per evaluation deployment. UTC epoch milliseconds for timestamps; integer micro-USD (1 USD = 1,000,000 units) for costs, rounded upward. Enable foreign_keys on every connection, WAL on supported local filesystem, bounded busy_timeout, explicit transactions and synchronous=FULL. No network call inside a transaction. No conversation memory or full CV storage; separate protected sanitized transcript audit table. A single schema.sql is initialized explicitly offline; no migration framework; startup validates schema and existing budget; missing/corrupt state fails closed.

## Ledger schema

The packaged schema uses SQLite STRICT tables and requires SQLite 3.37 or later.
```sql
CREATE TABLE credentials (
  id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  scope TEXT NOT NULL DEFAULT 'chat' CHECK(scope = 'chat'),
  activated_at_ms INTEGER NOT NULL,
  expires_at_ms INTEGER NOT NULL CHECK(expires_at_ms > activated_at_ms),
  revoked_at_ms INTEGER,
  max_queries INTEGER NOT NULL CHECK(max_queries >= 0),
  queries_used INTEGER NOT NULL DEFAULT 0 CHECK(queries_used >= 0 AND queries_used <= max_queries)
) STRICT;
CREATE TABLE budget (
  id INTEGER PRIMARY KEY CHECK(id = 1),
  max_calls INTEGER NOT NULL CHECK(max_calls BETWEEN 0 AND 100),
  max_cost_microusd INTEGER NOT NULL CHECK(max_cost_microusd BETWEEN 0 AND 5000000),
  calls_used INTEGER NOT NULL DEFAULT 0 CHECK(calls_used >= 0 AND calls_used <= max_calls),
  committed_microusd INTEGER NOT NULL DEFAULT 0 CHECK(committed_microusd >= 0 AND committed_microusd <= max_cost_microusd),
  fixed_cost_microusd INTEGER NOT NULL CHECK(fixed_cost_microusd > 0),
  stopped INTEGER NOT NULL DEFAULT 0 CHECK(stopped IN (0,1)),
  evaluation_closed_at_ms INTEGER,
  audit_purge_after_ms INTEGER,
  CHECK (
    (evaluation_closed_at_ms IS NULL AND audit_purge_after_ms IS NULL)
    OR (evaluation_closed_at_ms IS NOT NULL AND audit_purge_after_ms IS NOT NULL
        AND audit_purge_after_ms BETWEEN evaluation_closed_at_ms AND evaluation_closed_at_ms + 604800000)
  )
) STRICT;
CREATE TABLE rate_events (
  id INTEGER PRIMARY KEY,
  credential_id TEXT NOT NULL REFERENCES credentials(id),
  bucket TEXT NOT NULL CHECK(bucket IN ('chat','access')),
  admitted_at_ms INTEGER NOT NULL
) STRICT;
CREATE INDEX rate_window ON rate_events(credential_id, bucket, admitted_at_ms);
CREATE TABLE attempts (
  id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL UNIQUE,
  credential_id TEXT NOT NULL REFERENCES credentials(id),
  reserved_at_ms INTEGER NOT NULL,
  reserved_microusd INTEGER NOT NULL CHECK(reserved_microusd > 0),
  known_estimate_microusd INTEGER CHECK(known_estimate_microusd >= 0),
  outcome TEXT NOT NULL DEFAULT 'pending' CHECK(outcome IN ('pending','success','timeout','provider_error','invalid_output','cancelled','audit_error','bound_violation')),
  elapsed_ms INTEGER CHECK(elapsed_ms >= 0),
  input_tokens INTEGER CHECK(input_tokens >= 0),
  output_tokens INTEGER CHECK(output_tokens >= 0)
) STRICT;
CREATE TABLE question_audit (
  request_id TEXT PRIMARY KEY,
  credential_id TEXT NOT NULL REFERENCES credentials(id),
  created_at_ms INTEGER NOT NULL,
  question TEXT NOT NULL,
  answer TEXT,
  status TEXT NOT NULL CHECK(status IN ('pending','answered','partially_answered','unknown','out_of_scope','error')),
  evidence_ids_json TEXT,
  error_code TEXT,
  redacted INTEGER NOT NULL DEFAULT 0 CHECK(redacted IN (0,1)),
  completed_at_ms INTEGER,
  purge_after_ms INTEGER
) STRICT;
CREATE INDEX audit_expiry ON question_audit(purge_after_ms);
```

`max_queries` means lifetime provider-backed chat attempts, consumed when a provider attempt is reserved (even if timeout). Deterministic privacy refusals do not consume lifetime quota. Approved default reviewer token allocation: 50 provider attempts per token; explicit owner override allowed within the global 100-attempt and $5 caps. Allocation is not a reservation or guarantee. No owner web credential. Rate events use separate chat/access buckets (5/min each; access bucket retained for review); chat events count admitted authenticated chat requests including invalid questions and privacy-blocked requests. Denied sixth request does not extend window. Prune expired rate events; retain attempts and budget for entire evaluation. Persist activation and expiry exactly once (seven days = 604800 seconds), never derive from startup.

## Transactions — no financial settlement
1. Rate admission: `BEGIN IMMEDIATE`; recheck token hash/scope/expiry/revocation; count events in the selected bucket strictly newer than now minus 60 seconds. If count >=5 reject with Retry-After; otherwise insert and commit. Access summary uses its own bucket and never contacts the provider. Prune expired events; cap DB lock waits within request deadline. Invalid credentials do not enter the authenticated rate gate; existing edge controls mitigate anonymous abuse.
2. Validate bounded question, then run deterministic privacy guard. A blocked request keeps only its rate event and safe structlog metadata; no transcript, attempt, dedicated metric counter or lifetime/global consumption. For allowed questions prepare a bounded prompt and sanitized audit text outside the transaction.
3. Reservation and pending audit: `BEGIN IMMEDIATE`; recheck credential validity; verify stopped=0, queries_used < max_queries, calls_used < max_calls, committed + fixed_cost <= max_cost. Insert sanitized pending question and unique attempt row; increment both counters and committed amount in the same transaction. Commit before the single provider invocation. Any failure rolls back; zero provider calls. No network call in a transaction. No audit transcript for quota-denied requests.
4. Finalization: update attempt outcome, latency and available usage/estimate; finalize protected audit with validated sanitized answer/evidence or safe error. One transaction where practical; return success only after required audit write succeeds. No modification of reservation amounts, counters or lifetime usage. Timeout/crash/incomplete finalization retains full cost and count permanently. A pending attempt is evidence of a consumed reservation, not permission to retry.
5. Observed billable upper-bound violation: set persistent stopped=1, alert via safe diagnostic and return controlled failure. Persist an owner-protected billing-stop marker beside the ledger as a fallback and block all in-process storage instances. If neither write can persist, take the service out of paid mode and use the explicit restart and recovery gate in [development operations](DEVELOPMENT.md#billing-stop-recovery). Do not repair by reducing history, refunding, or recreating DB. Price/model/config changes require explicit review and a verified conservative bound; no silent change of fixed cost during evaluation.

Before dispatch, the service atomically sets `attempts.elapsed_ms` once for a pending reservation with its matching pending question audit. Pending attempts with a dispatch timestamp remain consumed and cannot be replayed. Finalization replaces the timestamp offset with the elapsed duration measured before finalization and stores available input, combined output including thinking, and the separate estimate. A contradiction quarantines the ledger and leaves incompatible output and cost estimates unknown. A late successful audit commit can coexist with a withheld response. The ledger schema is unchanged. The final dispatch read checks closure and credential state in one SQLite snapshot. External owner commits after that snapshot can race with authorized dispatch. See [the stop and drain procedure](DEVELOPMENT.md#owner-changes-at-the-dispatch-boundary).

## Observability without aggregation service
Use structlog event `privacy_request_blocked` with IDs, duration, status, llm_called=false and cost_usd=0. No matched text or blocked transcript. Derive counts from existing JSON logs and rows with SQLite tools, not a metrics table/API. Invalid provider output retains full reservation; do not store rejected raw answer. Pending/error outcomes and missing usage are not success or zero billed cost.

## Audit and credential lifecycle
Link attempts and audit records by request_id; no FK from attempts to audit because transcripts must be purgeable independently of accounting. Finalize audit with sanitized validated answer/evidence IDs or error code, never raw model output. Update only the pending outcome/audit record; pending after crash is distinguishable from success. Preserve accounting on audit failure. Keep timestamps in UTC, restrict file permissions and backups; owner-only offline reads. Approved transcript purge no later than 7 days after evaluation closes; owner records closure time and runs offline cleanup including controlled backups. Do not purge budget/attempt rows with transcripts. SQLite deletion alone may not securely erase old pages/WAL/backups; use encrypted storage and an appropriate disposal policy. Replacement credentials are new records with new IDs, expiry and assigned lifetime quota, created offline; revoke old credential when appropriate. Never reset global budget or reuse credential ID. No recovery token or secret stored in transcript.

## Fixed per-attempt cost formula
`worst_case_microusd = ceil(max_billable_input * input_rate + max_billable_output * output_rate + other_max_billable_charges)` with rates expressed in micro-USD/token. Use highest applicable price tier, count full prompt/system/schema overhead and all billed output including thinking. Disable tools, caching features and unbounded reasoning where possible. Pin provider model and verified pricing; use conservative full input bound rather than raw character estimates. If provider does not expose a defensible upper bound, disable paid calls. Persist one verified positive ceiling in budget.fixed_cost_microusd and copy it to each attempt. Round up; never refund. No price assumed. $5 / 100 = $0.05 average allowance, not a guarantee of 100 successful calls. At most min(100, floor(5,000,000 / fixed_cost_microusd)) attempts from a fresh ledger. The user-selected illustrative $0.02 in the simulator is not verified pricing. Use provider-side spending cap if genuinely enforced and available as defense in depth; dedicated provider key/project recommended.

## Invariants and tests
- Budget counters equal aggregate attempt counts and sum(reserved_microusd); verify at startup and fail closed on mismatch.
- No provider calls without committed reservation; max 100 attempts and 5,000,000 micro-USD committed.
- Test parallel reservations at last call/cost/token limit, exact boundaries, sixth rolling-window request, restart and crash after reservation, repeat finalization (no counter changes), ambiguous timeout, DB lock failure, malformed usage, missing pricing, expiration/revocation, missing DB.
- Test privacy-blocked requests: rate event and safe structured event only, unchanged lifetime/global call and cost counters, no audit/attempt row. Test output privacy rejection after a call retains accounting and stores no rejected answer.
- Metrics known estimates are not invoices; report permanently committed bound separately, and do not treat absent usage as zero.

No database has been deployed. Schema and transaction policy require implementation tests before release.

## Owner operations
Persistent host path (proposed) is `/opt/ai-candidate-agent/data/agent.db`. Inspect with `sqlite3 -readonly`. At closure, the owner runs `ops purge-audit --evaluation-closed-at <UTC-ISO8601>` with the actual closure time. The ledger commits closure and its deadline before transcript cleanup. Closure blocks authenticated admissions, new reservations and token issuance. Further runs can shorten the stored deadline and can delete due transcripts even after a previous cleanup failed. Reject future closure timestamps. The owner performs cleanup by the seven-day deadline, including controlled backups. Accounting and credential rows remain. Follow the [development operations](DEVELOPMENT.md#offline-owner-cli) for secure disposal and WAL handling.
