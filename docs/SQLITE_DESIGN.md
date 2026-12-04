# SQLite Data Model & Budget Enforcement

Version 0.2 | Proposed | Trace: SEC-01/02/10, COST-01–08, PRIV-05/06

## Storage decision
Use Python sqlite3 and a durable local volume, one DB per evaluation deployment. UTC epoch milliseconds for timestamps; integer micro-USD (1 USD = 1,000,000 units) for costs, rounded upward. Enable foreign_keys on every connection, WAL on supported local filesystem, bounded busy_timeout, explicit transactions and synchronous=FULL. No network call inside a transaction. No conversation memory or full CV storage; separate protected sanitized transcript audit table. Migrations/provisioning are offline; startup validates schema and existing budget; missing/corrupt state fails closed.

## Proposed schema
```sql
CREATE TABLE credentials (
  id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  scope TEXT NOT NULL CHECK(scope IN ('chat','metrics:read')),
  activated_at_ms INTEGER NOT NULL,
  expires_at_ms INTEGER NOT NULL CHECK(expires_at_ms > activated_at_ms),
  revoked_at_ms INTEGER,
  max_queries INTEGER NOT NULL CHECK(max_queries >= 0),
  queries_used INTEGER NOT NULL DEFAULT 0 CHECK(queries_used >= 0 AND queries_used <= max_queries)
);
CREATE TABLE budget (
  id INTEGER PRIMARY KEY CHECK(id = 1),
  max_calls INTEGER NOT NULL CHECK(max_calls BETWEEN 0 AND 100),
  max_cost_microusd INTEGER NOT NULL CHECK(max_cost_microusd BETWEEN 0 AND 5000000),
  calls_used INTEGER NOT NULL DEFAULT 0 CHECK(calls_used >= 0 AND calls_used <= max_calls),
  committed_microusd INTEGER NOT NULL DEFAULT 0 CHECK(committed_microusd >= 0 AND committed_microusd <= max_cost_microusd)
);
CREATE TABLE rate_events (
  id INTEGER PRIMARY KEY,
  credential_id TEXT NOT NULL REFERENCES credentials(id),
  admitted_at_ms INTEGER NOT NULL
);
CREATE INDEX rate_window ON rate_events(credential_id, admitted_at_ms);
CREATE TABLE attempts (
  id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL UNIQUE,
  credential_id TEXT NOT NULL REFERENCES credentials(id),
  reserved_at_ms INTEGER NOT NULL,
  reserved_microusd INTEGER NOT NULL CHECK(reserved_microusd >= 0),
  charged_bound_microusd INTEGER NOT NULL CHECK(charged_bound_microusd BETWEEN 0 AND reserved_microusd),
  known_estimate_microusd INTEGER CHECK(known_estimate_microusd >= 0),
  state TEXT NOT NULL CHECK(state IN ('reserved','completed','uncertain')),
  outcome TEXT CHECK(outcome IN ('success','timeout','provider_error','invalid_output','cancelled')),
  elapsed_ms INTEGER CHECK(elapsed_ms >= 0),
  input_tokens INTEGER CHECK(input_tokens >= 0),
  output_tokens INTEGER CHECK(output_tokens >= 0)
);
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
  purge_after_ms INTEGER NOT NULL
);
CREATE INDEX audit_expiry ON question_audit(purge_after_ms);
CREATE TABLE metric_counters (
  name TEXT PRIMARY KEY,
  value INTEGER NOT NULL CHECK(value >= 0)
);
```

`max_queries` means lifetime admitted chat questions, consumed when a provider attempt is reserved (even if timeout). Proposed initial reviewer token allocation: 100 each if separate browser/API tokens are issued, subject to shared global 100 attempts; can allocate smaller limits offline. Owner credential has zero chat queries. Rate events count admitted authenticated chat requests including invalid questions. Denied sixth request does not extend window. Prune expired rate events; retain attempts and budget for entire evaluation. Persist activation and expiry exactly once (seven days = 604800 seconds), never derive from startup.

## Transactions
1. Rate gate: `BEGIN IMMEDIATE`; recheck token scope/expiry/revocation; count admitted events strictly newer than now minus 60 seconds; if >=5 reject; otherwise insert event and commit. Reject if DB lock cannot be acquired within deadline. Rate limits use trusted server time; maintain synchronized clock.
2. Validate question and build bounded prompt outside write transaction. Persist sanitized accepted question with request ID and pending status before reservation; fail closed if audit insert fails. Never store rejected payloads.
3. Reservation: `BEGIN IMMEDIATE`; recheck credential validity; verify queries_used < max_queries, calls_used < max_calls, committed + worst_case <= max_cost; increment both counters and committed amount; insert attempt with state reserved, charged_bound=reserved; commit. Only then call provider once. Any failure rolls back before call. Reservation ID is unique. Never retry provider automatically.
4. Settlement: `BEGIN IMMEDIATE`; update only attempt in reserved state; if verified usage and pricing establish a conservative billable upper bound <= reservation, lower committed cost by difference and mark completed. Otherwise retain full reservation and mark uncertain. Store optional known estimate separately. Finalization must be idempotent. Do not refund attempt/query count. Crash leaves reserved row charged at full bound; no automatic refund or retry.
5. If observed costs exceed the bound, stop further provider calls, alert owner through safe diagnostics and investigate pricing/accounting; this is a release-critical invariant failure, not recoverable by adjusting history. A production implementation should persist a fail-closed circuit-breaker flag for this case.

## Audit and credential lifecycle
Link attempts and audit records by request_id; no FK from attempts to audit because transcripts must be purgeable independently of accounting. Finalize audit with sanitized validated answer/evidence IDs or error code, never raw model output. Use idempotent finalization; pending after crash is distinguishable from success. Preserve accounting on audit failure. Keep timestamps in UTC, restrict file permissions and backups; owner-only offline reads. Proposed transcript purge 7 days after evaluation closes; owner approves retention and runs scheduled or offline cleanup including backups. Do not purge budget/attempt rows with transcripts. SQLite deletion alone may not securely erase old pages/WAL/backups; use encrypted storage and an appropriate disposal policy. Replacement credentials are new records with new IDs, expiry and assigned lifetime quota, created offline; revoke old credential when appropriate. Never reset global budget or reuse credential ID. No recovery token or secret stored in transcript.

## Cost formula
`worst_case_microusd = ceil(max_billable_input * input_rate + max_billable_output * output_rate + other_max_billable_charges)` with rates expressed in micro-USD/token. Use highest applicable price tier, count full prompt/system/schema overhead and all billed output including thinking. Disable tools, caching features and unbounded reasoning where possible. Pin provider model and verified pricing; use conservative full input bound rather than raw character estimates. If provider does not expose a defensible upper bound, disable paid calls. No price assumed. $5 / 100 = $0.05 average allowance, not a guarantee of 100 successful calls. Use provider-side spending cap if genuinely enforced and available as defense in depth; dedicated provider key/project recommended.

## Invariants and tests
- Budget counters equal aggregate attempt counts and charged bounds; verify at startup and fail closed on mismatch.
- No provider calls without committed reservation; max 100 attempts and 5,000,000 micro-USD committed.
- Test parallel reservations at last call/cost/token limit, exact boundaries, sixth rolling-window request, restart and crash after reservation, duplicate settlement, ambiguous timeout, DB lock failure, malformed usage, missing pricing, expiration/revocation, missing DB.
- Metrics known estimates are not invoices; show reserved/committed bound separately, and do not treat absent usage as zero.

No database has been deployed. Schema and transaction policy require implementation tests before release.