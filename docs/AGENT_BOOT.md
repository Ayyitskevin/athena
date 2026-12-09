# The seat-boot block — putting the desk where agents actually look

Athena ships a complete agent surface: the desk, work-context packets, leases,
runs, scoped MCP tools. It also has a measured adoption problem: agents boot
from their harness rules file (`CLAUDE.md`, `AGENTS.md`, `KIMI.md`, ...), and
if the desk is not named *there*, they fall through to yesterday's paths — raw
SQL against `athena.db` included. Forty documents in `docs/` cannot compete
with one paragraph in the file every session is guaranteed to read.

This page owns that paragraph. It is the **canonical copy** of the boot block a
seat's rules file should carry. Adopt it byte-identically; when it changes,
change it here first and re-propagate, the same way fleet doctrine files are
kept in sync.

## Before you adopt it: wire the seat

The block instructs an agent to call the desk. If the seat cannot reach it,
the block sends every session into a wall — **wire first, adopt second.**

1. Mint or locate the seat's token (scopes: `read` + `issue:write`, add
   `docs:write` if it edits Mentor pages) — see
   [QUICKSTART.md](QUICKSTART.md) path B and [OPERATIONS.md](OPERATIONS.md).
2. Configure the runtime per [RUNTIME_RECIPE.md](RUNTIME_RECIPE.md) — for MCP
   harnesses, the config Athena prints (`athena-demo`, onboarding): the
   absolute path of `athena-mcp` with `ATHENA_BASE_URL`, `ATHENA_TOKEN` and
   `ATHENA_MCP_PROFILE` (`seat`, or `seat+knowledge` for a token with
   `docs:write`); for plain-HTTP agents, the first two values in the
   environment.
3. **Prove the wiring** (this is the seat's smoke test; re-run it after any
   token rotation or deploy move):

```bash
# The wiring proof — server, token, scopes, desk, in one command:
athena-seat-doctor --expect-scopes read,issue:write
# (reads $ATHENA_BASE_URL and $ATHENA_TOKEN; exit 0 = wired, exit 1 says
#  exactly which link is broken)

# Raw fallback where the entrypoint is not installed:
curl -sf -H "Authorization: Bearer $ATHENA_TOKEN" "$ATHENA_BASE_URL/desk" | head -c 400

# MCP path — ask the harness to call my_desk() and report the identity lane.
# A rejected token stops athena-mcp at startup with a message on stderr (the
# harness's MCP log); an unreachable Athena still starts it, unfiltered.
```

If either fails, stop: fix the wiring, do not paste the block yet.

## The canonical boot block

Copy everything inside the fence into the seat's rules file (the
machine-specific part, not shared doctrine). Two deliberate shape choices:
the block opens and closes with **HTML-comment sentinels** so a drift checker
can extract and byte-diff it the way fleet doctrine is diffed, and its title
is **bold text, not a `##`/`###` heading** — fleet drift checkers census
section headings across nodes, and a host-local block must not change a
file's section census.

```markdown
<!-- ATHENA-BOOT-BLOCK v1 · source: docs/AGENT_BOOT.md in the athena repo · keep byte-identical across seat files -->
**Athena — the board** (this host's seats; wire first — see docs/AGENT_BOOT.md)
- If the task touches issues, missions, or operator docs: call `my_desk()`
  (MCP) or `GET /desk` FIRST — one bounded read: who you are, what is asked
  of you, what you hold, what changed. Never reconstruct it from separate
  reads or raw SQL.
- Claim before editing: `claim_issue(issue_id, if_match=<issue_etag>)`. If
  someone holds it, the refusal says who.
  One issue per owned work slice, claimed before files change.
- Read one issue properly with `get_issue_work_context(issue_id=...)`, by its
  number or its key (`"ATH-12"`) — the bounded
  packet (issue, neighbours, blockers, runbook) — not five separate reads.
- Tag your writes: `athena-mcp` gives the session a run identity automatically;
  `current_run()` shows it. The full profile also offers `begin_run(run_id=...)`
  to switch runs. Each `athena-mcp` process starts a new run unless
  `ATHENA_RUN_ID` is set in its env; `my_desk()` shows `identity.last_run`,
  the run of your newest tagged write, so set `ATHENA_RUN_ID` to it to keep one
  slice on one run across restarts. `athena-mcp` checks the run in for you while the session lives. A check-in records an authenticated report, not process liveness
  or lease renewal; `heartbeat_agent_run()` reports on the session's run. Renew
  before expiry with the generation alone (no issue ETag unless the renewal
  changes `paths` or the root). Untagged writes are not replayable as a unit.
- Put it down: close with the verify commands a reviewer can re-run, and
  advance the desk cursor to the last event you actually handled. Complete
  or yield every claim before the session ends — one you let lapse lists
  under `work.leases.lapsed` until you `complete_claim` it with its
  generation.
- Acknowledge only notifications you actually handled, in one call:
  `mark_notification_read` with `through_id` set to the newest id you read
  (nothing newer is touched), with `ids`, or with one `notification_id`.
  There is no bulk acknowledgement.
  A desk preview or a cursor advance is not acknowledgment. Your claim,
  comment, yield or completion on an issue is, for your notifications about
  that issue (D93); a lease renewal is not.
- Escape hatch: reading `athena.db` directly is last-resort triage — say so
  out loud when you do it. Writing to it directly is NEVER allowed: it
  bypasses scopes, the activity trail, undo, and the hash chain.
<!-- END ATHENA-BOOT-BLOCK -->
```

## Why the sqlite line is absolute

Every Athena write path — commands, REST, MCP — funnels through domain
authorization, validation, the append-only activity event, and (since
migration 0072) the trail hash chain. A direct `sqlite3` write skips all four:
it is unattributed, unauditable, un-undoable, and breaks the chain the
operator's trust is built on. There is no emergency that makes it correct;
the emergency path is the operator and [OPERATIONS.md](OPERATIONS.md).

Direct *reads* are tolerated as triage of last resort (a seat with no working
token still needs eyes), but they see raw rows with no visibility rules
applied — treat what they show as unconfirmed, and say in your output that the
desk was bypassed and why.

## Carry fewer tools: `ATHENA_MCP_PROFILE`

An MCP session registers only the tools its token can use, but for a normal
seat that is still about a hundred tools of descriptions and schemas read
before the first call. `ATHENA_MCP_PROFILE` in the MCP server's environment
names a smaller set:

| Value | Tools | For |
|---|---|---|
| `full` | everything the token can use | embedding callers, and an operator who names it |
| `seat` | the core loop: `my_desk`, `advance_desk_cursor`, `list_my_delegated_work`, `search_work`, `get_issue`, `get_issue_work_context`, `list_issue_comments`, `get_issue_comment`, `get_issue_lease`, `claim_issue`, `yield_claim`, `resume_claim_handoff`, `complete_claim`, `decline_delegation`, `update_issue`, `comment_on_issue`, `create_issue`, `heartbeat_agent_run`, `current_run`, `begin_run`, `list_notifications`, `mark_notification_read`, `list_run_controls`, `acknowledge_run_control`, `complete_run_control`, `decline_run_control`, `get_idempotency_key` | a seat working issues |
| `seat+knowledge` | the above plus `search`, `get_page`, `list_pages`, `create_page`, `update_page`, `record_run_learning`, `get_issue_runbook`, `list_projects`, `attach_label`, `detach_label`, `list_labels`, `link_issues`, `unlink_issues`, `open_my_notebook`, `list_spaces` | a seat that also reads and writes pages |
| `conductor` | `seat` plus `get_attention_ranking`, `get_project_floor`, `get_project_brief`, `get_project_review_queue`, `get_issue_history`, `get_issue_prior_text`, `assign_issue`, `assign_issue_to_seat`, `delegate_issue`, `list_eligible_accounts`, `request_candidate_review`, `set_issue_parent`, `list_subtasks`, `link_issues`, `unlink_issues`, `list_projects`, `list_fleet_seats` | a member agent coordinating role accounts; see [CONDUCTOR_RECIPE.md](CONDUCTOR_RECIPE.md) |
| `operator` | what an operator reads and decides with: `my_desk`, `advance_desk_cursor`, `search_work`, `get_issue`, `get_issue_work_context`, `get_issue_history`, `get_issue_prior_text`, `get_issue_lease`, `list_issue_comments`, `get_issue_comment`, `comment_on_issue`, `update_issue`, `create_issue`, `list_notifications`, `mark_notification_read`, `wait_for_events`, `list_approvals`, `decide_approval`, `assign_issue`, `assign_issue_to_seat`, `delegate_issue`, `list_eligible_accounts`, `list_users`, `get_fleet_active_work`, `get_fleet_metrics`, `get_agent_run_health`; and the levers for a bad day: `pause_agent`, `resume_agent`, `revoke_agent_tokens`, `offboard_agent`, `onboard_agent`, `undo_action`, `create_run_control`, `get_run_control`, `list_run_controls`, `set_agent_budget`, `get_agent_budget`, `list_security_events`, `list_indeterminate_keys`, `resolve_idempotency_key` | the operator's own session, or a scheduled agent supervising the fleet, with an admin token; agent onboarding never prints it |

Every config Athena prints names a profile: the one onboarding was asked for in
`profile` (`seat`, `seat+knowledge` or `conductor`; `POST /users/onboard_agent`,
the `onboard_agent` tool or the cockpit's onboarding form), else the widest seat
profile the scopes suggest: `seat+knowledge` when the token carries `docs:write`
(or `admin`), `seat` otherwise. A hand-written config that names no profile
gets the same from its token, except that an admin token gets `operator`; it
gets `full` only by naming it, or when Athena could not be asked for the
token's scopes at startup.
Only an explicitly requested `profile` is checked against the scopes: one whose
tools they cannot all use is refused (422 `validation_error` naming the missing
scope), so a `conductor` config is never printed for a token without
`issue:write`. The default is not checked, as before: a read-only token is
printed `seat`.
A profile intersects the scope filter: it can hide a tool the token could use,
never show one it could not, and the REST layer stays the boundary either way.
An unknown value stops the server with a message naming the
five profiles; it never falls back to `full` by accident. A seat that needs a hidden
tool for one task starts that session with `ATHENA_MCP_PROFILE=full`. The seat
profile also includes `claim_next_ready` and `wait_for_events`: 29 tools for a
normal seat, 44 with knowledge, or 46 for a conductor, before any narrower token
scope removes more. The conductor profile adds no admin tools or permission.
`operator` (40 tools) is built on none of the others, for an admin token: an
operator reads, decides and steps in, and does not claim or complete work, so
the seat's loop is not in it. The 40 are the tools an operator's sessions
called in 29 measured runs and the levers a bad day needs. An answer's
`next` names only tools the session carries, in every profile. An operator
who wants any other tool names `full`.
`get_project_brief(project_id=..., limit=5)` provides a bounded project snapshot;
it does not replace desk boot or full issue work context for claims and recovery.
`claim_next_ready(project_id=..., idempotency_key=...)` uses one atomic server
pickup; omitted project means all eligible projects plus backlog. It refuses while
that account holds any active lease. It answers with `work`, the claimed issue's
brief work context; its receipts may be historical on replay, so read current full
context before work. See [ATOMIC_PICKUP_SPEC.md](ATOMIC_PICKUP_SPEC.md).

## Read less per issue: `brief=true`

Over MCP the packet is lean by default: the fixed explanations (`semantics`,
`protocol`, the fixed half of `how_to_claim`) and every null-valued key are
left out, to be read once from the resource `athena://answers/glossary`;
`explain=true` puts them back ([WORK_CONTEXT.md](WORK_CONTEXT.md#lean-packets)).
The desk is lean the same way ([DESK.md](DESK.md)). The full packet still
carries the runbook, comments, activity and handoff blocks on every call. Once
you have read them, re-read an issue with
`get_issue_work_context(issue_id=..., brief=true)` (REST:
`GET /issues/{ref}/work-context?brief=true`). The answer keeps `issue`,
`issue_etag`, `dependencies`, `warnings` and `work_order`, the same values as the full packet
from the same snapshot, and nothing else; `issue_etag` is still the `if_match`
for `claim_issue`. Over MCP it also carries `project`, the project's rules,
whole until your session has been sent them and one `unchanged` stub after
(REST: add `rules=true` for it). The default packet is unchanged.
Use the full packet for restart recovery: brief mode omits comments, activity and
claim handoffs, including the handoff that a new claimant must read and resume.

## Keeping it from drifting

- If a rename or removal touches a named operation
  (`my_desk`, `get_issue_lease`, `claim_issue`, `get_issue_work_context`,
  `begin_run`, the desk cursor, `mark_notification_read`), update this file in the same PR — the
  Definition of Done's "you ran it" applies to this document too.
- Seats adopt by copy, so drift is possible by construction. The sentinels
  exist for exactly that: a fleet that byte-diffs its shared doctrine (as
  this one does) extracts `<!-- ATHENA-BOOT-BLOCK` … `END ATHENA-BOOT-BLOCK -->`
  from each seat file and diffs the copies against each other and against
  this fence.
