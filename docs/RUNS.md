# Athena Run Contract

Athena treats replayable runs as a projection of the append-only `activity` log.
There is no mutable authoritative `runs` table: a run exists when events share the
same run metadata. Cooperative check-ins are a separate sidecar signal and never
change replay history.

## Headers

Clients that want deterministic replay stamp writes with:

- `X-Athena-Run`: the current run id.
- `X-Athena-Parent-Run`: the parent run id, when this run was spawned by another.
- `X-Athena-Fork-From-Event`: the parent activity event id after whose shared prefix
  this run diverged.

Browser actions normally omit all three headers and remain ordinary activity rows.

Lineage coordinates must name something real. `X-Athena-Parent-Run` is kept only
when that run has actually been written (it is a bound run), and
`X-Athena-Fork-From-Event` only when it names a real activity event — belonging to
the named parent run, when one survives. A coordinate that fails is stored as
`NULL` rather than rejected, because these headers remain correlation hints rather
than authorization. This prevents fabricating ancestry out of thin air; it
deliberately does **not** restrict *which* real run you may name, because
cross-actor lineage is a feature: the fork contract exists so one agent can
continue another's visible run, and automation parents its firing onto the
triggering actor's run. A rule firing on an untagged trigger therefore keeps its
real fork point while having no parent run.

The server reserves the `automation:` run-id namespace for the automation engine,
which mints deterministic per-firing ids (`automation:rule-N:event-M`) in-process.
A client-supplied `X-Athena-Run` value in that namespace is dropped to untagged at
the request edge, so a client cannot pre-stamp a rule's predictable firing id and
suppress it via the engine's activity-derived idempotency guard. Naming a reserved
run as a `X-Athena-Parent-Run` or fork point is unaffected — forking a child run
from an automation run stays legitimate.

## Trace context

A write may also carry the W3C trace pair, `traceparent` and `tracestate`, so an
operator can go from an Athena event to the trace the agent's own spans belong
to, and back. It has exactly the standing the lineage headers have: **a hint,
never authorization, never used to grant anything.**

- **Validated, then dropped if malformed.** `traceparent` is
  `version-traceid-parentid-flags` in lowercase hex; version `ff` is reserved,
  version `00` has exactly four fields, and an all-zero trace or parent id is
  invalid. `tracestate` is up to 32 `key=value` members and 512 characters, and
  is kept only beside a valid `traceparent`. A malformed value is dropped with
  a logged reason naming the header and the rule (never the value), and the
  write goes on as if it were absent.
- **Stored beside the event.** A native event recorded under a valid trace gets
  one row in `activity_event_traces`: its trace id, the `traceparent` and the
  `tracestate`. The event's `detail` is never touched. Imported history gets no
  trace from the request that delivered it, and a recorded trace cannot be
  changed or removed.
- **Read back.** `GET /events` (and `wait_for_events` over MCP) gives a traced
  event its `trace_id`; an untraced event reads exactly as before.
  `GET /events?trace_id=<32 hex>` reads one trace's events, within what the
  caller may already read. With `ATHENA_TRACE_URL_TEMPLATE` set (an http(s) URL
  containing `{trace_id}`), the issue, run and lineage pages link each traced
  event into the tracing UI.
- **From an MCP session.** `athena-mcp` takes `TRACEPARENT` and `TRACESTATE`
  from its environment, as a CI job or a tracing wrapper sets them, and sends
  them on every request the session makes, its check-ins included. A malformed
  value is said on standard error, by name only, and not sent.

## Cooperative Check-ins

An agent may report that it is still working under a client-chosen run identifier
without creating an activity event:

```text
PUT /agent-runs/heartbeat
Authorization: Bearer <agent token with a write scope>
Content-Type: application/json

{"run_id":"goal-123"}
```

The bearer identity must be a user marked as an agent. Its token must have at least
one write scope (`issue:write`, `docs:write`, or `admin`). The request body contains
at most one nonblank, printable, 1–200 character `run_id`; the server derives the
agent and timestamps. Control, bidi-formatting, zero-width, line-separator, and
invalid Unicode characters are rejected; visible Unicode is NFC-normalized. The run
is the request's own: omit `run_id` and the run the request is tagged with
(`X-Athena-Run`) is reported; a `run_id` that is not that run is refused
`422 run_id_mismatch`; without the header, `run_id` is required. A header the server
would drop or reshape (a reserved namespace, over 200 characters, not a printable
run id) is refused `422 run_header_invalid`, never read as absent. MCP callers use
`heartbeat_agent_run()` under the same rules: `athena-mcp` tags every request with
the session's run (`current_run()`). An `athena-mcp` process also sends this PUT
itself, every `ATHENA_MCP_CHECKIN_SECONDS` (45; `0` sends none), from the
session's first write until the process ends: a live session's claim is then
not raised as silent, and a session that dies is raised within the stale
threshold instead of at its lease's end. It is still a report by the agent's
own process, not something Athena verified.

The first accepted PUT records `first_seen_at`. Every accepted repeat for that same
agent and run refreshes the server-owned `last_seen_at`, so callers should send PUTs
periodically while work continues. This refresh is intentionally not a durable
idempotency replay: omit `Idempotency-Key`, and never send a client timestamp.

The response reports `age_seconds` and a `reporting_state` of exactly
`reporting_recently` or `stale`. Athena calculates both from server time and
`ATHENA_AGENT_RUN_STALE_SECONDS` (90 seconds by default); client clock skew cannot
keep a report fresh. Mission Control exposes these check-ins separately from
activity-derived run health, including agents that have only checked in. Headline
counts use one latest report per agent across full retained history; the separate
recent-history rows and compatibility totals remain bounded.

Athena also caps durable check-in cardinality per agent with
`ATHENA_AGENT_RUN_MAX_CHECKINS_PER_AGENT` (1,000 by default). Once full, a new run
id replaces that agent's oldest check-ins among runs holding no live lease, in the
same transaction (D94), so a new session's check-in is recorded and the table stays
at the ceiling. It receives `409` only when every row that could make room belongs
to a run holding a live lease; existing run ids remain refreshable. The replaced
row was a finished session's last report: the run's events stay in the activity
log. A client should keep one stable id for one logical run, never mint a new id
for each heartbeat.

A check-in is a cooperative observation, not a process supervisor or work lease. It
does not prove the agent's OS process is alive, append heartbeat events to the
activity log, auto-finish a run, revoke credentials, assign or take over work, or
authorize another actor to mutate the run. Stale state is an operator signal only.
A heartbeat-only identifier does not create a replayable activity run; that happens
only when activity events are written with the same run id.

A run check-in and a **worker** ([`WORKERS.md`](WORKERS.md)) answer different
questions and are deliberately separate. A check-in says "this credential reported
this run recently" and carries no control flag, so a stale row can never read as
"killed". A worker says "this process runs here, and it can be asked to stop" —
the one place a control flag belongs. Both derive staleness the same way, and
neither observes an OS process.

An operator who wants to reach one live run — hand it guidance, ask it to wind
down, or ask for a structured fresh-context handoff — records a **run control**
([`RUN_CONTROLS.md`](RUN_CONTROLS.md)): a bounded request bound to the run's
owner (the run binding when one exists, else the run's sole check-in agent),
which only that agent can read and settle. Controls are request records over
this run model; they add no run table and no second feed.

Mission Control derives headline state from one newest check-in per agent across the
agent's full retained history. Older and parallel run ids stay in the bounded recent
history but do not each add another stale headline signal. Timestamp ties resolve by
run id, so REST, MCP, and web select the same deterministic latest report.

## Active claimed work

Mission Control also joins each agent-held issue lease to the exact tagged claim
event, cooperative check-in, current holder controls and eligibility, visible open
blockers, and replay readiness. The same admin-only projection is available at
`GET /fleet/active-work` and through `get_fleet_active_work`. It uses one server-time
snapshot and reports explicit attention reasons; it never treats a claim or
heartbeat as proof that work is executing.

Claim acquisition and same-holder renewal require the current strong root issue
ETag. When the active holder instead calls `POST /issues/{id}/yield` or MCP
`yield_claim`, Athena atomically removes the lease and records `claim_yielded` with
the supplied reason. Claim, renewal, and yield events inherit the ambient run
headers/context, so use the same stable run id for the whole logical execution.
Yield does not change issue assignment, contributors, status, dependencies, or
automatically select another holder, and it does not finish or close the run.

See [ACTIVE_WORK.md](ACTIVE_WORK.md) for the complete operator workflow, retry and
restart behavior, privacy contract, bounds, and limitations.

## Replay And Lineage

- `GET /activity?run_id=...` returns one run's activity newest-first.
- `GET /events?run_id=...` returns one run's activity oldest-first for replay.
- `GET /activity/runs/{run_id}/lineage` reconstructs the parent/child tree from
  `run_id`, `parent_run_id`, and `forked_from_event_id`.
- `GET /activity/runs/{run_id}/replay` returns a portable JSON artifact with the
  run's first at most 5,000 ordered events plus light lineage metadata. Inspect
  `partial`: when true, this is a bounded prefix, not the complete run.

The exporter uses 500-event pages and clips the focal payload at 5,000 events
(`src/athena/core/run_replay.py`). `event_count` counts returned events; when
`partial` is true it is only a lower bound on the whole run. Lineage summaries
have their own partial markers. The database export below uses the same builder
and does not bypass this cap. Missing or not-completely-visible runs are not
returned as a purportedly complete visibility-filtered replay.

For an exact evidence file referenced by a clipped packet, use the
[continuation recovery recipe](CONTINUATION.md#recover-exact-evidence).
Recovering that file completely does not clear a replay's `partial` flag or prove
the full run history was recovered. Replay is never permission to repeat effects.

Operators can write the same artifact from a database file:

```bash
athena-export-run /var/lib/athena/athena.db goal-123 /exports/run-goal-123.json
```

Existing artifact files are not replaced unless `--overwrite` is passed.
Admins can also open `/admin/agents/runs`, filter to one agent, and copy the
matching `athena-export-run` command for any tagged agent run.

## Determinism Contract

Replay is a read of recorded facts, not a re-execution of side effects. A consumer
can trust these event fields as the replay-safe envelope:

- `id`: monotonic activity id; this is the replay order.
- `actor_id`, `verb`, `target_kind`, `target_id`, `detail`: the recorded action.
- `run_id`, `parent_run_id`, `forked_from_event_id`: the run/fork coordinates.

These fields are observational, useful for humans but not enough to re-drive work:

- `actor_name`: resolved from the current user row.
- `created_at`: wall-clock timestamp for display; order by `id`, not time text.
- Rendered HTML, current issue/page state, search snippets, and notification state.

Handlers that want replayable work must record the result of any nondeterministic
operation as an event or artifact before another handler depends on it. Do not make a
projection depend on the current clock, random ids, network calls, or model output
unless that value was already written into the log. Changing a verb or the meaning of
`detail` is a contract change: add tests for the old and new shape rather than
silently changing replay semantics.

## Forking

Forking starts with a read-only contract request:

```text
GET /activity/runs/{parent_run_id}/fork?from_event_id={event_id}&fork_run_id={child_run_id}
```

The endpoint validates that `{event_id}` is visible and belongs to the parent run.
It returns the visible shared-prefix events through that point and the exact headers
to put on subsequent writes. Those later writes are the child fork.

This keeps the fork point on the log itself: replay the parent prefix through
`forked_from_event_id`, then continue with the child run's own events.
