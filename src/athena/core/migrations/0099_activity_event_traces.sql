-- 0099_activity_event_traces: the W3C trace an event was recorded under
-- (requirement O5 of docs/plans/OPERATOR_SPEC.md, decision D72).
-- FORWARD-ONLY: once applied anywhere, never edit this file -- add a new one.
--
-- A seat that writes to Athena usually writes spans to a tracing system too.
-- A write may carry `traceparent` and `tracestate`; the request edge validates
-- them (core/trace_context.py) and drops a malformed value rather than refuse
-- the write. The single event writer records a valid pair here, in the event's
-- transaction: one row per native event recorded under a trace, keyed 1:1 to
-- the event, immutable, and nothing in `detail`.
--
-- A side table, for the reasons 0086 gives for the event facts: the trail's
-- hash chain covers the activity row under a pinned recipe, so a column would
-- be a stored fact it does not cover; most events carry no trace; and readers
-- of `detail` must not have to see through a suffix (PR #442 put the pair at
-- the end of `detail`, which two of its readers had to learn to strip).
--
-- The row is a hint, never authorization: nothing reads it to decide who may
-- do what. It is not attested by the chain, and imported history never gets
-- one (the trace belongs to the request that delivered it, not to the event).
CREATE TABLE activity_event_traces (
    event_id    INTEGER PRIMARY KEY REFERENCES activity(id),
    trace_id    TEXT NOT NULL CHECK (
                    length(trace_id) = 32 AND trace_id NOT GLOB '*[^0-9a-f]*'
                ),
    traceparent TEXT NOT NULL CHECK (length(traceparent) BETWEEN 55 AND 2048),
    tracestate  TEXT CHECK (tracestate IS NULL OR length(tracestate) <= 512)
);

-- Coming back from a trace: GET /events?trace_id= and the activity page read
-- the events of one trace in id order.
CREATE INDEX idx_activity_event_traces_trace
    ON activity_event_traces (trace_id, event_id);

CREATE TRIGGER activity_event_traces_native_event_required
BEFORE INSERT ON activity_event_traces
WHEN NOT EXISTS (
    SELECT 1 FROM activity AS a
     WHERE a.id = NEW.event_id AND a.imported_at IS NULL
)
BEGIN
    SELECT RAISE(ABORT, 'native activity event required');
END;

CREATE TRIGGER activity_event_traces_immutable_update
BEFORE UPDATE ON activity_event_traces
BEGIN
    SELECT RAISE(ABORT, 'activity event traces are append-only');
END;

CREATE TRIGGER activity_event_traces_immutable_delete
BEFORE DELETE ON activity_event_traces
BEGIN
    SELECT RAISE(ABORT, 'activity event traces are append-only');
END;
