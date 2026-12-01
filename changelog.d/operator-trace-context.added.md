- **Writes carry W3C trace context, beside the event (operator specification
  O5).** A write's `traceparent` and `tracestate` are validated (a malformed
  value is dropped with a logged reason, never refused) and stored in a new
  side table, never in `detail`. `GET /events` and `wait_for_events` give a
  traced event its `trace_id`, and `GET /events?trace_id=` reads one trace's
  events. With `ATHENA_TRACE_URL_TEMPLATE` set, the issue, run and lineage
  pages link each traced event into the tracing UI. `athena-mcp` takes
  `TRACEPARENT` and `TRACESTATE` from its environment and sends them on every
  request of the session. A trace is a hint: it never changes who may do what.
