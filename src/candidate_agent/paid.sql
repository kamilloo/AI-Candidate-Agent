CREATE TABLE paid_release (
  id INTEGER PRIMARY KEY CHECK(id = 1),
  ledger_id TEXT NOT NULL UNIQUE CHECK(length(ledger_id) = 36),
  startup_digest TEXT,
  startup_expires_ms INTEGER,
  worker_active INTEGER NOT NULL DEFAULT 0 CHECK(worker_active IN (0,1)),
  CHECK ((startup_digest IS NULL) = (startup_expires_ms IS NULL)),
  CHECK (worker_active = 0 OR startup_digest IS NULL)
) STRICT;

CREATE TABLE paid_attempts (
  attempt_id TEXT PRIMARY KEY REFERENCES attempts(id),
  reserved_microusd INTEGER NOT NULL CHECK(reserved_microusd = 500000)
) STRICT;

CREATE TABLE paid_credentials (
  credential_id TEXT PRIMARY KEY REFERENCES credentials(id)
) STRICT;

CREATE TRIGGER require_paid_attempt BEFORE INSERT ON attempts
WHEN NEW.reserved_microusd != 500000
BEGIN
  SELECT RAISE(ABORT, 'ledger transitioned to paid accounting');
END;

CREATE TRIGGER freeze_historical_attempt BEFORE UPDATE ON attempts
WHEN OLD.reserved_microusd != 500000
BEGIN
  SELECT RAISE(ABORT, 'historical attempt is immutable');
END;
