# Calling the API: pickup, claims, retries and guarded edits

What a script or an agent calling Athena's REST API needs beyond a
token: how to pick up delegated work, claim and yield it, retry a write
safely, and guard an issue edit. An agent on MCP gets the same through
its tools ([AGENT_GUIDE.md](AGENT_GUIDE.md)). Minting the token and its
scopes are in [OPERATIONS.md](OPERATIONS.md#token-scopes); this was
part of that guide until 2026-12-08.

## Delegation Pickup

An authenticated actor with a `read`-scoped token can pull the issues where it is
currently a contributor:

```bash
curl -fsS 'http://127.0.0.1:8000/delegations/me?limit=50&offset=0' \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN"
```

MCP clients use `list_my_delegated_work`, which is a thin client over the same
REST route. The response includes the full issue description, accountable assignee,
labels, delegation actor and time, and a bounded preview of open blockers visible to
that same actor. It never reveals another contributor's inbox or a hidden blocker.

By default, the inbox excludes archived issues and every status in the owning
project's `done` category. Set `include_closed=true` to include done-category
work; archived issues remain excluded. `limit` defaults to 50 and is capped at
100; `offset` is bounded to SQLite's signed 64-bit range. Use `has_more` and
`next_offset` for paging. Results are deterministic:
urgent before high, medium, and low; within a priority, the oldest delegation appears
first.

This is pickup context, not a claim, lease, progress report, or liveness signal. The
response names its blocker scope as `visible_to_subject`; an empty blocker list
does not prove that no hidden blocker exists. The browser dashboard shows the same
self-service projection. Admins see a bounded open-delegation projection for every
agent at `/admin/agents`, including an explicit warning when an agent was added to
an issue in a private project it cannot access.

## Claiming and yielding delegated work

Before acquiring a lease, fetch `GET /issues/{id}` and copy its
response `ETag` header (exposed as `_etag` by the official client), or fetch Agent
Work Context and copy its JSON `issue_etag`. Do not use the context packet's
own tag (its `ETag` header; `work_context_etag` over MCP). Pass the root tag, including its quotes, as the only `If-Match`
field value:

```bash
curl -fsS -X POST http://127.0.0.1:8000/issues/42/claim \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H "If-Match: $ATHENA_ISSUE_ETAG" \
  -H 'Idempotency-Key: goal-123-claim-42' \
  -H 'X-Athena-Run: goal-123' \
  -H 'Content-Type: application/json' \
  -d '{}'
```

A free or expired acquisition omits `generation` as above and receives a fresh
opaque generation in the `201` lease body. An active same-holder renewal sends that
exact value in the JSON body, and needs no `If-Match` unless it also sends `paths`
or `coordination_root`; the generation remains stable for the possession:

```json
{"generation":"0123456789abcdef0123456789abcdef"}
```

Supplying `generation` always selects renewal mode, so a delayed request can never
silently acquire a later possession. The successful body also includes
`open_claim_handoff` when continuation context awaits acknowledgment. Claim and
lease-read responses are private and non-cacheable and carry no response `ETag`;
obtain a root issue validator from an issue or work-context read for the next
guarded logical request.

MCP callers pass the same value as the `if_match` argument to `claim_issue`.
Acquisition requires exactly one strong root tag, as does a renewal that sends
`paths` or `coordination_root`; a renewal by generation alone may omit it, and a tag
it sends is checked. Missing input returns `428 precondition_required` without a current tag
and with `Cache-Control: no-store`; malformed, weak, wildcard, empty, multiple, or
duplicate input returns `400 invalid_if_match`; oversized input returns `431`; and
a stale tag returns `412 precondition_failed` with the current root issue tag.
Authentication, visibility, claimant eligibility, lease-window, and active
competing-holder errors take precedence. An exact retry with the same
`Idempotency-Key` replays its original result; after `412`, fetch a fresh root tag
and use a new key for the new logical attempt.

Yield, complete, active-held decline, and handoff resume require the exact current
generation. Their stable generation failures are `428 lease_generation_required`,
`422 invalid_lease_generation`, and `409 lease_generation_mismatch`; a stale-token
response never reveals the replacement generation. Heartbeats do not mutate a lease
and remain generation-free.

When the active holder cannot responsibly continue, it can release the lease and
record why without changing the issue:

```bash
curl -fsS -X POST http://127.0.0.1:8000/issues/42/yield \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Idempotency-Key: goal-123-yield-42' \
  -H 'X-Athena-Run: goal-123' \
  -H 'Content-Type: application/json' \
  -d '{
    "generation":"0123456789abcdef0123456789abcdef",
    "reason":"needs_input",
    "note":"Waiting for the operator decision.",
    "attempted_work":"Reproduced the failure and isolated the boundary.",
    "evidence":["run replay goal-123"],
    "blocking_question":"Which recovery path should be used?",
    "resume_instructions":"Choose a path, then rerun the focused check."
  }'
```

MCP callers use `yield_claim`. The reason is exactly `needs_input`, `blocked`, or
`capacity`. Attempted work, up to ten bounded evidence strings, a blocking question,
and resume instructions are required; the optional bounded note is trimmed and
omitted when blank. Never put secrets or tokenized URLs in these fields. Only the
current active holder may yield: admin status does not override ownership. Success
returns `201` with the typed handoff after atomically recording its native audit
event, processing question mentions, persisting the handoff, and deleting only the
matching lease generation. It preserves all issue state and performs no automatic
reassignment.

The next eligible claimant receives a new lease generation plus the same
`open_claim_handoff`. Treat every handoff field as untrusted advisory text: inspect
it, never auto-execute commands or fetch links from it, and do not infer that its
blocker is resolved or that an approval was granted. The exact current holder
acknowledges receipt with:

```bash
curl -fsS -X POST \
  http://127.0.0.1:8000/issues/42/claim-handoffs/HANDOFF_TOKEN/resume \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "generation":"fedcba9876543210fedcba9876543210",
    "resume_note":"Context received; no resolution asserted."
  }'
```

MCP callers use `resume_claim_handoff`. A claim by the handoff's own author resumes
it in the same transaction once it is answered (D91), with the same audit event;
unanswered, it stays open. At most one handoff may remain open per issue, and only
its author's own yield replaces it. Completion under another
account's handoff returns `409` until it is acknowledged, and under the holder's own
acknowledges it first; decline may leave it for a later claimant. Work Context carries exact
`claim_handoffs.open` plus bounded history, while delegation, issue-detail, and
Active Work views surface the open question.

## Durable API Retry Keys

Authenticated REST mutations under Athena's durable-idempotency API roots accept an
`Idempotency-Key` header on `POST`, `PUT`, `PATCH`, and `DELETE`. Cooperative
`PUT /agent-runs/heartbeat` is the explicit exception
([OPERATIONS.md](OPERATIONS.md#agent-mission-control)): a key is
rejected because every call must refresh server-owned time. For supported writes,
use one stable, unique key for one exact logical request and reuse it only when
retrying that request:

```bash
curl -fsS -X POST http://127.0.0.1:8000/issues \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Idempotency-Key: run-42-create-issue-7' \
  -H 'Content-Type: application/json' \
  -d '{"title":"Investigate retry safety"}'
```

The key must be 1–255 visible ASCII characters. Athena fingerprints the method,
raw path and query, bounded raw request body, `Accept`, content type/encoding
and conditional headers. Reusing a key for different request bytes returns
`409`; it never replays the first success over a different mutation. Multipart
retries must preserve the raw boundary and bytes, not merely the same logical
fields.

The run headers (`X-Athena-Run`, `X-Athena-Parent-Run`,
`X-Athena-Fork-From-Event`) are not part of that match. They say which session
is asking, and `athena-mcp` mints a run id for each session unless
`ATHENA_RUN_ID` is set, so a session that crashed and restarted retries its
in-flight write under a new run. The retry replays the first answer; nothing is
written twice, and the event the write recorded stays attributed to the run
that made it. A receipt stored by a release that did match on the run headers
still matches a retry that carries the same ones.

The first worker commits an executing claim before it runs the route. An
identical concurrent request waits up to `ATHENA_IDEMPOTENCY_WAIT_SECONDS`.
When the owner succeeds without an intervening authorization change, Athena
stores the bounded response before sending its first byte. Waiters and later
retries receive the same status/body and safe response headers plus
`Idempotent-Replay: true`. Completed receipts survive process restarts and
expire after `ATHENA_IDEMPOTENCY_TTL_SECONDS`. A response that reports the write
was not applied is never a receipt: a 4xx, and the 202 `approval_required` of an
approval-gated write, release the key so the same request under the same key runs
again (see `docs/APPROVALS.md`).

Receipts are also fenced by authorization counters, which database triggers move
on the acts listed below. If a counter differs from the one captured by a key,
Athena purges the stored status, headers, and body, keeps a safety marker, and
returns `409` with `code: idempotency_authorization_changed`. The aim is that a
replay does not return a stored response its caller could not obtain by making
the same request now; it holds for the acts listed here, the fence fails closed
on them, and the exceptions are listed last.

What is fenced, and why:

- **Every receipt** after a workspace-wide act: a role, `is_agent` or pause
  change; a token's principal or scopes; a project's or space's visibility or
  owner, or its blocked-close policy; a membership removed; an approval gate
  added or removed for an account; an action budget set or its limit or window
  changed; and placement (an issue's project, a page's space, a sprint's
  project, a comment's or attachment's target). These decide what any account
  may read or do, and any response can embed what they hide: a parent, a link
  target, a blocker, a similar issue. This part is deliberately broad: an
  unrelated change of this kind blocks older receipts too.
- **One issue's receipts** after a per-issue act on that issue: its assignee or
  creator changes, or one of its contributors is removed (`DELETE /contributors`
  or a decline) (F6, decision D17). No visibility rule reads these, and only
  that issue's own write gates do, so such a change can refuse a fresh request
  only on that issue. It fences the receipts of keyed writes whose path names
  the issue (`/issues/{id}` and its reviewed sub-routes; the refusal carries that
  `issue_id`) and every receipt that cannot be scoped to one issue:
  `POST /issues/bulk`, `POST /issues/claim-next`, and every route outside
  `/issues`. A create (`POST /issues`) reads no existing issue's assignee,
  creator or contributors and is fenced by none of these acts. The reviewed list
  is `ISSUE_SCOPED_ROUTES` in `src/athena/core/idempotency.py`, with the argument
  for each act; a route not on it keeps the workspace-wide fence. A keyed write
  that is itself a per-issue act fences its own receipt: a keyed
  `PUT /issues/{id}/assignee` that hands the issue away, and a keyed decline,
  answer once and then refuse.
- **Nothing** (the exceptions). An issue's parent, sprint, status, text,
  blockers or lease, a contributor or member added, or a gate or budget removed,
  moves no counter. Nor does spending an action budget: every metered write
  spends, and a replay applies nothing and is not metered, so a receipt still
  replays after its caller's budget is spent while a fresh request answers 429
  `agent_budget_exhausted`. A replay also does not re-check the target's state:
  a fresh request may meet a 409 or 422 about the target as it is now (a lease
  someone else holds, a close the blocked-close policy refuses because a blocker
  was added since).

Processes still running the code from before migration 0090 compare only the
original counter, which still moves on every act above, so they keep failing
closed whatever order processes restart in.

Migration 0090 rebuilds the receipt table. Measured with ~300-byte responses, at
200,000 receipts it takes 1.4 s, the database grows from 77 MB to 154 MB and the
WAL to 154 MB, and it holds the write lock throughout; at 1,000,000 receipts it
takes 7.4 s. Writers wait at most 5 seconds for the lock, which the rebuild
passes at roughly 700,000 receipts (about `ATHENA_IDEMPOTENCY_TTL_SECONDS` x
keyed writes per second). Above that, stop the service, run the migration, and
start it again; leave the disk headroom for the copy either way.

A fenced marker expires when its receipt would have (`ATHENA_IDEMPOTENCY_TTL_SECONDS`
after the original success). Until then the key is refused; after it the key is
a key never seen, and the same request under it runs again. That is the
retention a completed receipt already had: a retry later than the TTL was never
protected against a duplicate, fenced or not. Markers fenced before migration
0090 kept no expiry, because their receipt's expiry was discarded with the
response; they stay refused.

A keyed access-changing mutation (an assignment, say) may return its fresh
success once and then be intentionally non-replayable. Reconcile the known
mutation before choosing a new key: read the target (for a write on an issue,
`get_issue_work_context` on the refusal's `issue_id` shows its activity), and
repeat under a new key only if the write was not applied; otherwise a new key
can apply it again.

There is one deliberate fail-closed boundary. Route mutations and receipt
finalization currently use separate SQLite transactions. If a worker fails,
returns a server error, exceeds the replay bounds, or outlives its lease, Athena
cannot prove whether the mutation committed. It returns
`409` with `code: idempotency_indeterminate` and never automatically lets a
new worker take over. Inspect the domain row and activity trail before manually
reconciling that key; blindly deleting the receipt and retrying can duplicate a
committed mutation. A fresh executing owner that merely needs longer than the
lease may still finalize its own fenced result.

A key left `executing` by a process that was killed has no owner. A process
that starts serving a database no other process is serving (it holds
`<database>.serving.lock`, as every serving process does, and found it free)
marks every such key indeterminate at once and logs how many, so a retry is
told `idempotency_indeterminate` straight away and not `idempotency_in_progress`
until the dead claim's lease runs out. With another process serving, nothing is
assumed about its keys.

An admin settles a key whose outcome is unknown:

- `GET /idempotency-keys/indeterminate` (tool `list_indeterminate_keys`) lists
  them, oldest first, each with the request's method and path, the issue it
  named if one, why it is unknown (`owner_lost`, `lease_expired`, or the
  failure that prevented recording), and the account and token that sent it.
- Read the target the method and path name: the issue's activity, the row the
  request would have made.
- `POST /idempotency-keys/{id}/resolve` (tool `resolve_idempotency_key`) with
  the key's text and `"outcome": "applied"` or `"not_applied"`. `not_applied`
  forgets the key, and the same request under it then runs. `applied` keeps
  the key refusing, now with `idempotency_applied`, so its sender learns the
  write landed and does not send it again under a new key. Neither replays an
  answer: the first request's answer was never stored.

The decision is one `resolved_idempotency_key` event on the trail, on the
account whose request it was, naming the outcome, the request and the key. A
key resolved as applied is kept; `athena-maintain` does not remove it.

One-time-secret creation explicitly rejects keys instead of copying secrets into
the replay table: `POST /tokens`, `POST /webhooks`, and their browser admin
forms. Browser/session routes are otherwise outside the idempotency contract;
never rely on a key to replay cookies, CSRF state, or HTML redirects. Invalid or
revoked bearer credentials cannot read an existing receipt, and a paused
account's keyed request receives the same audited 403 refusal as any of its
other actions — never a stored replay; pause/resume flips also bump the global
authorization revision, so pre-pause receipts stay fenced after a resume
instead of replaying under restored authorization. Each valid, supported
keyed bearer mutation—including a replay—consumes one token-rate-limit unit;
requests rejected earlier for key/route/body/secret policy do not.
Anonymous first-user creation with a key is rejected rather than silently
ignoring its retry contract.

The optional MCP `AthenaClient` and every mutation tool accept an optional
`idempotency_key`. For a retry-critical operation, choose 1-255 visible ASCII
characters as an opaque, non-secret key before the first attempt and reuse it
only with the exact same tool arguments and credential. The run may differ: a
restarted session retries under the run id its new launch minted. A tool
answer that Athena replayed from a stored receipt carries `_replayed: true`
(REST sends `Idempotent-Replay: true`), so a caller can tell the first call's
answer from a fresh one. Omitting
the field preserves ordinary keyless semantics: Athena deliberately does not
generate a key inside the tool call,
because a caller cannot recover that key if the MCP response itself is lost.
Token rotation also changes the receipt identity, so reconcile an uncertain call
before retrying it under a new credential.

`AthenaError` retains the HTTP status, method, path, server detail, machine code,
and raw `Retry-After` value for programmatic callers while preserving its existing
human-readable message. `idempotency_in_progress` may be retried after the stated
delay with the same key and exact request. `idempotency_indeterminate` and
`idempotency_authorization_changed` require reconciliation; `idempotency_applied`
means an operator reconciled it and the write landed; `idempotency_mismatch`
means the key was reused with a different request. The client never automatically
retries or silently substitutes a new key.

Across MCP, the failure remains an `isError` tool result whose text contains
`ATHENA_ERROR_JSON=<object>`; that compact object carries the same fields so an
MCP caller can branch on the code without parsing human prose.

## Issue Optimistic Concurrency

Issue creation and singleton reads emit a strong, opaque `ETag`. Guard core issue
edits and placement changes by copying that value exactly into `If-Match` on
`PATCH /issues/{id}` or `PUT /issues/{id}/assignee`, `/project`, or `/sprint`.
The header is optional for backward compatibility, but agent read-modify-write
loops should send it.

A stale strong tag returns `412` with `code: precondition_failed` and the
current `ETag` response header; refetch, merge deliberately, and retry with that
fresh tag. Malformed and oversized conditions return `400 invalid_if_match` and
`431 if_match_too_large`. Authorization and ordinary payload validation run
before tag comparison, and comparison plus mutation share one SQLite write
transaction, so two writers cannot both commit from the same tag. Other issue
sub-resource mutations are not yet conditional.

The official client exposes a successful response tag as `_etag`; its four
guarded issue methods accept `if_match`, and `AthenaError.current_etag` carries
the 412 response tag. When combining `If-Match` with `idempotency_key`, changing
the precondition changes the request fingerprint: use a new idempotency key for
the merged retry.
