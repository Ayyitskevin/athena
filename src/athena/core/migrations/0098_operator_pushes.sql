-- 0098_operator_pushes: what the operator push sent (requirement O4.1 of
-- docs/plans/OPERATOR_SPEC.md).
-- FORWARD-ONLY: once applied anywhere, never edit this file -- add a new one.
--
-- The push sends four rows of the ranked attention queue to a topic the
-- operator configured: an approval waiting, a question to the operator, a run
-- control that expired unread, a lapsed claim. Each is sent once. A row is
-- known by its signal, its source and its freshness, so an approval asked
-- again, which is a new request, is sent again, and the same request is not.
-- Only a send that succeeded is kept: a failed one is tried on the next pass.
CREATE TABLE operator_pushes (
    id INTEGER PRIMARY KEY,
    signal TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_id INTEGER NOT NULL,
    freshness TEXT NOT NULL,
    sent_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (signal, source_kind, source_id, freshness)
);
