CREATE TABLE evaluation_attempts (
  attempt_id TEXT PRIMARY KEY REFERENCES attempts(id)
) STRICT;

DROP TRIGGER require_paid_attempt;
CREATE TRIGGER require_paid_attempt BEFORE INSERT ON attempts
WHEN NEW.reserved_microusd != 20000
BEGIN
  SELECT RAISE(ABORT, 'ledger transitioned to evaluation accounting');
END;

DROP TRIGGER freeze_historical_attempt;
CREATE TRIGGER freeze_historical_attempt BEFORE UPDATE ON attempts
WHEN OLD.reserved_microusd != 20000
BEGIN
  SELECT RAISE(ABORT, 'historical attempt is immutable');
END;
