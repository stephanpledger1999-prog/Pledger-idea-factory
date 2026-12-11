-- Run liveness and visible failure reasons (fixes runs left "running" for hours, 2026-12-10).
-- heartbeat_at: the worker making the run touches it every 30 s while it lives. A running
-- run whose heartbeat stopped is abandoned (worker crashed or the app restarted) and the
-- app settles it: partial when it kept outputs, otherwise stopped.
-- failure_reason: one sentence for a person on why a run did not finish completely.
ALTER TABLE generation_run ADD COLUMN heartbeat_at timestamptz;
ALTER TABLE generation_run ADD COLUMN failure_reason text;
CREATE INDEX generation_run_running_idx ON generation_run (heartbeat_at) WHERE status = 'running';
