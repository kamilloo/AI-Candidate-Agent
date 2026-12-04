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
