-- 0004: store the provider result with the operation so a recovered step never resends
-- a succeeded call (ADR 0007, rule 3).
ALTER TABLE external_operation ADD COLUMN result jsonb;
