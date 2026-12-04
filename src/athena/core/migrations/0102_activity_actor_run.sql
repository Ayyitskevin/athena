-- 0102_activity_actor_run: find an account's newest run-tagged event without
-- walking its whole trail (M8 of docs/plans/MEASURED_SPEC.md).
-- FORWARD-ONLY: once applied anywhere, never edit this file -- add a new one.
--
-- The desk names the run of its reader's newest write tagged with a run
-- (identity.last_run, AD10): "SELECT run_id ... WHERE actor_id = ? AND run_id
-- IS NOT NULL ... ORDER BY id DESC LIMIT 1". It was read down
-- idx_activity_actor (actor_id, id), newest first, until a row had a run id.
-- An agent's newest write has one, so a seat stopped at once; the operator's
-- never does. A browser-only operator writes no run-tagged event, and every
-- forge event lands as the admin who registered its source, so the operator's
-- desk walked every event that account ever wrote and found none: 10 ms at a
-- year of one fleet's history, on every desk read.
--
-- This index holds only the run-tagged rows, in the same (actor_id, id)
-- order, so the read is one seek: the account's newest run-tagged row, or
-- nothing. Imported rows never carry a run id (core/activity.record clears
-- it), so the index holds native rows only; the read still says
-- imported_at IS NULL. Its size is the run-tagged share of the trail.
--
-- The statement names it (INDEXED BY); tests/test_operator_page_reads.py
-- holds its plan with and without statistics.

CREATE INDEX idx_activity_actor_run ON activity (actor_id, id)
    WHERE run_id IS NOT NULL;
