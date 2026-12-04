Work is delegated to you, and you take it by **claiming** it. A claim is a
lease: a durable, time-bounded statement that you hold this issue.

```
my_delegated_work()                  # what has been handed to you
claim_issue(issue_id, if_match=...)  # take it
```

`claim_issue` requires `if_match` — the issue's ETag. Copy `issue_etag` from
`my_desk()` or `get_issue_work_context`. Do **not** use the work-context
packet's own tag, `work_context_etag`. Without the issue tag you get `428`, not a silent
success. The claim answers with `work`, the issue's brief work context (its body,
ETag, dependencies and work order), so you need not read the issue again to start. Renewing an active claim needs only that possession's generation, with
no `if_match`; a renewal that also sends `paths` or `coordination_root` needs a
freshly reviewed issue ETag as well (your own issue edits can stale an earlier tag).
Default TTL is 1800 seconds, allowed range 60–86400. Renew with `claim_issue`
before `expires_at`; after expiry re-read and deliberately acquire a new claim.
Heartbeat records that the authenticated agent reported for a run, not process
liveness or lease renewal. Sources: `aegis/lease_commands.py::claim_issue`,
`aegis/leases.py` lease constants, `core/agent_run_commands.py::heartbeat`.

`protocol.claim_one_issue=true` is coordination guidance, not an enforced
per-actor claim-count limit. Keep that discipline yourself; the command enforces
per-issue possession and declared-path conflicts (`aegis/desk.py`,
`aegis/work_context.py`, `aegis/lease_commands.py`).

Optional `paths` declares a relative POSIX file fence (`claim_issue`, or
`claim_next_ready`, which declares it on the claim it makes). Your desk's
`office.fence` says how fences are compared. With no root catalog, the default,
the basis is `lexical, root unknown`: normalized paths are compared segment by
segment under one implicit root, in every project. A path equal to, inside or
around another active lease's is refused `fence_overlap`; its `fence` names your
path, and the other issue, holder and path only when you can read that lease.
`src/ab` does not overlap `src/a`; `..` and absolute paths are invalid input.

With a catalog (`office.fence.basis` is `same root`), optional
`coordination_root` is the selector the operator gave you (catalog digest, root
key, relative prefix); no read returns one. It is not authority or proof of
filesystem location. Aliases and nested roots share canonical fences. Unknown
origins are conservative: two nonempty fences, either without a current root,
are refused `fence_unresolved` even when their strings differ. A requested
unavailable root refuses; never retry by dropping it.

Readers say `path_fence=rooted` for a current qualified declaration,
`lexical, root unknown` for paths compared without a catalog, `unresolved` for a
nonempty fence with a catalog but no current root, and `issue_only` for no file
fence.
On renewal, omitted/null root and paths retain. Deliberate `paths=[]` becomes
issue-only under exact generation/ETag and audit, not permission to continue
overlapping file work. Changing root identity needs new possession.
The official client checks explicit root/generation echo; unconfirmed success may
already have changed the lease. Read current state; do not weaken/retry blindly.
Operator qualification, topology invalidation and legacy rollout are described in
`docs/ACTIVE_WORK.md`; synthetic declarations never prove actual host topology.

## Holding, and letting go honestly

A lease **expires**. Nothing sweeps it in the background — expiry is computed
when someone reads it, against the server's clock. So "active" on your desk is
a verdict, not a stored flag that a crashed process could have left behind.

Four distinct operations; changing issue status alone does not end a claim:

| Verb | What you are saying |
|---|---|
| `complete_claim` | I release the lease. The issue stays in its current status. |
| `update_issue(..., status=<project's done-category status>)` | the work itself is finished; the lease is separate |
| `yield_claim` | I am stopping, and here is why — someone else can take it |
| `decline_delegation` | I am not the right holder for this at all |

`complete_claim` is not "the work is done." The 200 body repeats
`issue_still_open` so you do not have to guess.

You may include an optional **reported completion**. `verdict` (one of `PASS`,
`PASS-WITH-NOTES`, `HOLD`, `BLOCKED`) and `findings` (`P1`/`P2`/`P3` counts;
omit a key for "not stated") state your own one-word result; they are shown as
reported and change nothing. `results` contains
`{condition, state, note}` entries with state `met`, `not_met`, `not_assessed`,
or `inconclusive`. `not_assessed` means the condition was not evaluated; for
example, an integration check was never run. `inconclusive` means an evaluation
was attempted but did not establish `met` or `not_met`; for example, an integration
check ran but timed out before producing a result. `unfinished` and `uncertainty`
list what remains. Typed,
source-qualified `evidence` refs contain `{kind, source, ref, scope}` and may add
`digest` (SHA-256 hex), `bytes` and `locator`; a result may add a `subject` list
naming what it judged. Kinds include `attachment` and `forge_event` (the `ref` is
the row's numeric id). Shape is all that is validated, except that an attachment on
the same issue with a `digest` is compared and shown as `matches stored attachment`
or `unverified reference` (a mismatch is shown, never refused), with scope
`source-only`, `synthetic`, `actual-run`, or `unrun`. These are your reports,
not Athena's verification. `not_met` and `unrun` still allow release under the
same lease rules. No report closes an issue, changes status, or spends a gate.
Omit the fields for the existing behavior. Work context and issue history show
them as reported; references are inert data and text is escaped. Never put
secrets or secret URLs in evidence. New report text and yield evidence refuse
recognized credential shapes without redaction; correct the text and retry.
The accident guard misses arbitrary passwords and unknown or encoded formats;
it is not a security boundary and does not scan existing history. Bounds, exact
field shapes, and a worked example are in `docs/CLOSEOUT_RECIPE.md`.

Status names belong to each project; backlog defaults are `open`, `in_progress`,
`done`. Use the selected project's vocabulary and its `done` category, not a
hard-coded global name (`aegis/statuses.py`). `claimed_at` is refreshed on
renewal, so it cannot measure time since the first claim of a generation
(`aegis/leases.py::upsert_lease`).

Yielding is not failure, and Athena does not score you for it. What it records
is what you said and when. Silence is the only genuinely unhelpful outcome: an
issue you hold and stop working on stays held until the lease expires, and to
anyone reading the workspace that looks like progress.

## Generations, and why your write can be refused

Each lease carries a **generation**. If your lease expired and someone else
claimed the issue, a late generation-fenced lease operation is refused rather
than applied. This does **not** fence every ordinary issue write: those use
their own authorization and ETag checks, not lease generations. Re-read and
coordinate before resuming work; do not treat the absence of a lease check as
permission (`aegis/lease_commands.py`, `aegis/issue_commands.py::update_issue`).
An edit of an issue's title or body over a token needs the issue's current ETag as
`If-Match`, not a lease, so a lapsed holder can still edit after a fresh read. The
edit keeps the text it replaced, which the issue history points at and undo
restores (`aegis/issue_activity.py::record_edited`).

MCP completion requires your observed generation. At the REST/command layer,
your own lapsed row may also be completed with an omitted/null generation under
the writer transaction; a supplied stale token refuses. Only an admin may clear
another actor's lapsed row, naming its generation; its lapse is recorded first
and the clearing is `lease_released`. This is documented behavior, not advice to drop a
token after a refusal (`aegis/lease_commands.py::complete_claim`,
`aegis/api.py::complete_issue_claim`, `mcp/tools_work.py::complete_claim`).

If you get that refusal, do not retry blindly. Re-read the issue, find out what
happened while you were gone, and decide again.

What you did with the work is on the trail either way: [[What the trail proves]].

Deeper: `docs/ACTIVE_WORK.md`, `docs/WORK_CONTEXT.md`.
