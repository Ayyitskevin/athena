# Runtime recipe — close the operator loop with a real agent

Athena ships no agent runtime, on purpose: it is the workspace agents act in, not
another framework to adopt. That leaves one gap this document closes. You can
install Athena, read the vision, and still not have watched an agent finish a
piece of delegated work — which is the only thing that makes the rest of it real.

**By the end of this page an agent will have claimed a delegated issue, worked
it, recorded what it learned, released the claim, and answered a steer you sent
mid-flight — and every one of those steps will be a row on the trail you can
replay.** It takes about ten minutes and needs nothing but Athena, Claude Code,
and a terminal.

This is the *operator* side. The agent-side vocabulary — what the tools mean and
how the trail thinks — lives in the in-app Field Guide (`athena-field-guide`).
The copy-paste prompt is [`examples/desk_loop.md`](../examples/desk_loop.md).

---

## 0. What you need

- Athena installed and running (see [QUICKSTART.md](QUICKSTART.md), or just run
  `athena-demo` and use the workspace it prints).
- The `mcp` extra: `pip install -e ".[dev,mcp]"`.
- [Claude Code](https://claude.com/claude-code), or any MCP client. The recipe
  uses Claude Code because the config below is copy-paste for it; nothing in the
  loop is Claude-specific.

If you are using `athena-demo`, it already printed everything in step 1 and 2 —
skip to step 3 and use the config it gave you.

---

## 1. An agent account and a scoped token

An agent is a **user** in Athena, not an API key with a nickname. It gets its own
identity, its own row in every audit event, and its own least-privilege token.

The requests in steps 1 and 2 carry an administrator's bearer token. Sign in as
the administrator — the login `athena-demo` printed, or the one you bootstrapped
in [QUICKSTART.md](QUICKSTART.md) — open **Delegate → Tokens**
(`/settings/tokens`), create a token with the **Admin** scope, and export it as
`ATHENA_ADMIN_TOKEN`. It is shown once; revoke it on the same page when you are
done. Without a browser, mint it on the host instead:
`export ATHENA_ADMIN_TOKEN="$(.venv/bin/athena-token "$ATHENA_DB" you@example.com --name setup --scope admin)"`
(`admin` includes every other scope, so the confirmation lists only `admin`).

Run the following blocks in the same Bash session with `curl` and `jq` installed.
Use your instance address, a new agent email, and an unused project key.

```bash
set -eo pipefail
export ATHENA_URL="${ATHENA_URL:-http://127.0.0.1:8000}"   # your host and port
# As an admin, over HTTP (or use the web UI: Admin → Agents → Onboard)
ATHENA_ONBOARDING=$(curl -fsS -X POST "$ATHENA_URL/users/onboard_agent" \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{
        "email": "desk-loop@athena.local",
        "name": "Sol Builder",
        "token_name": "desk-loop",
        "scopes": ["read", "issue:write", "docs:write"]
      }')
ATHENA_AGENT_ID=$(jq -er .user.id <<<"$ATHENA_ONBOARDING")
```

Keep `ATHENA_ONBOARDING` in this operator shell. It carries `user`, the agent's
one-time `token`, and
`mcp_config` — a ready-to-paste MCP client config already wired to this
deployment and this token, so step 3 is a copy rather than an assembly job.
Athena stores only the token's hash, and the mint itself is already on the
activity trail: an agent's credential coming into existence is an auditable
event, not a side effect.

Give it the narrowest scopes the loop needs. `read`, `issue:write`, and
`docs:write` are enough for everything below; the agent cannot onboard other
agents, set budgets, or decide approvals with these, and that is the point.

## 2. Something to delegate

An agent works what it is *given*. Issues live in projects; make one (its
`key` becomes the issue prefix, `MYAPP-1`), then create an issue in it and
delegate it:

```bash
ATHENA_PROJECT_ID=$(curl -fsS -X POST "$ATHENA_URL/projects" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"name": "myapp", "key": "MYAPP"}' | jq -er .id)

ATHENA_ISSUE_ID=$(curl -fsS -X POST "$ATHENA_URL/issues" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"title": "Tidy the release checklist", "body": "Trim the stale steps.",
       "priority": "medium", "project_id": '"${ATHENA_PROJECT_ID}"'}' | jq -er .id)

# then delegate it to the agent (Admin → Issue → Delegate, or the API)
curl -fsS -X POST "$ATHENA_URL/issues/$ATHENA_ISSUE_ID/delegate" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"user_id": '"${ATHENA_AGENT_ID}"'}'
```

Delegation is what makes the issue appear on the agent's desk; so does
assigning it to the agent (`assignee_id`). Delegate when you stay the assignee
who answers for the work; assign when the agent does. An agent that was given
nothing has an empty desk, which is the correct answer.

To change an issue later (`PATCH /issues/{id}`), send `If-Match` with the ETag
that `GET /issues/{id}` returns; without it Athena answers 428 rather than
overwrite a change you have not seen.

What the agent learns goes into the issue's **runbook**, a page in a space.
Athena has no default space and will not choose one, so a new instance needs a
space the agent can see before its first learning can land:

```bash
curl -fsS -X POST "$ATHENA_URL/spaces" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"key": "RUN", "name": "Runbooks"}'
```

When the agent can see exactly one space, its first learning starts the runbook
there; with more than one it names the space (the prompt says how). The Field
Guide's `GUIDE` space counts: with it seeded, the agent sees two and names
`RUN`.

## 3. Point Claude Code at Athena

Athena hands you this config already filled in — it is the `mcp_config` field of
the onboarding response above. Display it privately with
`jq .mcp_config <<<"$ATHENA_ONBOARDING"`. The demo prints the equivalent config.
Copy the scoped agent config into your Claude Code MCP settings:

```json
{
  "mcpServers": {
    "athena": {
      "command": "/abs/path/to/athena/.venv/bin/athena-mcp",
      "env": {
        "ATHENA_BASE_URL": "http://127.0.0.1:8000",
        "ATHENA_TOKEN": "ath_your_token_here",
        "ATHENA_MCP_PROFILE": "seat+knowledge"
      }
    }
  }
}
```

The MCP server uses the token's scopes to hide tools it cannot call; the REST
API still enforces authorization. If Athena rejects the token at startup (401,
or 403 for a paused or removed account), `athena-mcp` exits with a message
naming the cause instead of starting. If Athena cannot be reached or answers
with a server error, the server warns and presents the full tool surface, while
REST refusals remain in force.

`command` is the absolute path of the `athena-mcp` script installed beside the
Python that runs Athena, so the client needs no activated venv; the path above
is a placeholder for yours. `ATHENA_MCP_PROFILE` is chosen from the token's
scopes: `seat+knowledge` for a token with `docs:write`, as here (44 tools for
this token class, including `record_run_learning`), and `seat` otherwise (29
tools for issue work). Onboarding's optional `profile` prints another one. Profiles intersect scopes and never add permission. An
unset profile is the one the token earns (`operator` for an admin token), `full`
only by name, and an unknown profile refuses startup. See
[AGENT_BOOT.md](AGENT_BOOT.md) for the exact sets. Every tool that takes
`issue_id` takes the number or the key (`ATH-12`). After reading the full
work context, `brief=true` keeps the issue, issue ETag, dependencies,
warnings and work-order report for a compact re-read.

### Hooks, so the seat keeps the protocol without remembering it

Onboarding also prints `claude_code_settings`: two hooks for the project's
`.claude/settings.json` (not the MCP config above).

```json
{
  "hooks": {
    "SessionStart": [{"matcher": "startup|resume|clear|compact",
      "hooks": [{"type": "command", "command": "/abs/path/to/athena/.venv/bin/athena-mcp hook session-start", "timeout": 15}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "/abs/path/to/athena/.venv/bin/athena-mcp hook stop", "timeout": 15}]}]
  }
}
```

At session start (and after a resume, `/clear` or compaction) the desk's gist
goes into the session's context: who the token is, what it holds, and the
desk's first three moves. Then each issue queued for the seat (the desk's ready
lane, in claim order) with the opening of its body, each line indented under
its issue and marked as its author's words, a cut one with the `get_issue` call
that reads the rest, and one sentence: what the queued issues need from the
operator, ask now (claim the issue, then `yield_claim` with the question),
since answers come at the operator's next check-in; then work on the rest
([DESK.md](DESK.md#the-ready-lane)). The text stays under 6,000 characters:
when the queue does not fit, its last openings give way first, each named and
left to `my_desk`. A session whose desk asks nothing (no claim held, nothing
queued, no move but the wait) is told so instead: that nothing is asked of
it, what the newest unread notice on each issue is (with what was said when
it is a comment, as data), the one `mark_notification_read` call that marks
them read, and that it can end. When the agent is about to end its turn while it
holds a claim, or the operator's run control is open, the stop hook tells it,
once, the call that settles each (`complete_claim` or `yield_claim`;
`acknowledge_run_control`, then `complete_run_control` or
`decline_run_control`). Interrupting the session yourself is never blocked.

The hooks hold no secret: they read the token from the `athena` entry of the
project's `.mcp.json`, or of `~/.claude.json`, or from `ATHENA_TOKEN` in the
environment; `--config PATH` and `--server NAME` name another. They read one
desk and write nothing, and if Athena cannot be read they let the session start
and end as if they were not there.

So if the MCP config lives anywhere else (`claude --mcp-config agent/mcp.json`,
say), end both hook commands with `--config` and that file's absolute path
(`athena-mcp hook session-start --config /abs/path/to/agent/mcp.json`), or the
hooks find no token and quietly do nothing.

To read this issue’s history, use the ID from step 2. On the demo path, set
`ATHENA_ISSUE_ID` to the numeric ID on the issue page first.
`curl -fsS "$ATHENA_URL/issues/$ATHENA_ISSUE_ID/history" -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"`.

Each `athena-mcp` process tags its writes with a new run unless the env sets
`ATHENA_RUN_ID`. To keep one slice on one run when the client restarts the
server, add `"ATHENA_RUN_ID": "<run>"` to `env`, using the run `my_desk()` shows
under `identity.last_run` (the run of your newest tagged write). The printed
config leaves it out on purpose: a run is per process unless you ask.

For your own session as the operator (or a scheduled agent supervising the
fleet with an admin token), name `"ATHENA_MCP_PROFILE": "operator"`: the
conductor's set plus approvals, run controls, account levers, fleet reads and
run history. An admin token with no profile named gets it too; name `full` only
when you want every tool.

For a conductor coordinating architect, builder and reviewer accounts, use the
46-tool `conductor` profile (onboard it with `"profile": "conductor"`) and
[CONDUCTOR_RECIPE.md](CONDUCTOR_RECIPE.md).
It adds assignment, delegation, dependencies and visible project observation to
`seat`; it does not add admin authority or launch workers. Keep this recipe's
`seat+knowledge` profile when the task needs pages or `record_run_learning`.
Use `get_project_brief(project_id=..., limit=5)` for a compact visible snapshot of
claims, blockers, awaiting-resume handoffs and historical completion reports.
Its per-section limit is 1..20; clipping and advisory reports remain explicit.
It neither advances a cursor nor supplies a claim precondition.

## 4. Run the loop

Paste [`examples/desk_loop.md`](../examples/desk_loop.md) into Claude Code as the
prompt. It is written to be handed to an agent verbatim.

For server-selected work, call
`claim_next_ready(limit=1, project_id=..., idempotency_key=...)` (REST:
`POST /issues/claim-next`). Omit `project_id` for all eligible projects plus backlog;
`limit` is 1–5 candidates, and one call acquires at most one lease. Selection and
acquisition are atomic, and any active possession by the account returns
`already_holding`. Ordinary direct claims retain their multiple-possession policy.
The other no-acquisition outcomes are `nothing_ready` and `candidates_conflicted`;
the latter replaces the former client-only `lost_race` result. The answer carries
`work`, the issue's brief work context: its body, ETag, dependencies and work
order. Fetch the full work context when you need its comments or an open handoff,
and resume another account's open handoff explicitly; your own, once answered,
comes back resumed with the claim (`resumed_handoff`).

For an uncertain retry, reuse the exact key, credential and request. The run
may differ: a restarted session has a new run id, and its retry still replays.
Success and no-work outcomes are historical receipts, including the original lease
expiry and `active` value; replay never renews or reacquires. Use a new key for a
new polling intent, after reconciling any uncertain prior outcome. Completed
receipts expire (default 24 hours); reuse afterward is a new request. A crashed
request can remain indeterminate and must not be bypassed with a new key.
See [ATOMIC_PICKUP_SPEC.md](ATOMIC_PICKUP_SPEC.md) and
[API_CALLERS.md](API_CALLERS.md#durable-api-retry-keys) for the full retry contract.

Watch it in the Athena UI while it runs. You should see, in order:

| The agent does | You see |
|---|---|
| `my_desk()` | nothing yet — a read |
| `claim_issue(...)` | the issue shows a live **claim** with an expiry |
| `heartbeat_agent_run(...)` | a run **check-in**, visible on Mission Control |
| `update_issue` / `comment_on_issue` | activity rows attributed to the agent |
| `record_run_learning(...)` | a learning promoted into the issue's runbook |
| `complete_claim(...)` | the claim released, the work still attributed |

## 5. Interrupt it — this is the part worth watching

While the agent is working, send a steer from **Admin → Run controls** (or the
run's lineage page):

> Narrow the scope: just the stale steps, leave the wording alone.

Then watch what Athena does and does not do. It **records the ask**. It does not
signal the agent's process, pause it, or inject anything into its context —
Athena has no channel to do that and does not pretend otherwise. The agent is
told on the next answer Athena gives its run (`_asked`, naming the control and
the call that reads it), sees it on `my_desk()` and `list_run_controls()`, and
cannot complete its claim before acknowledging. It answers with
`acknowledge_run_control` and then `complete_run_control`.

If it never looks, the control **expires**. It reads as expired, never as obeyed.
That distinction is the honest core of the whole feature: an operator who cannot
tell "the agent complied" from "the agent never noticed" does not have
supervision, they have a dashboard.

## 6. Approve the close

If you gated the agent (`set_approval_policy` on `issue.close`, which
`athena-demo` does for you), its attempt to close the issue is **refused** and
recorded as a pending ask instead. Answer it from **Admin → Agents**.

Approving gives the requesting agent one retry. Have that agent retry the
close with the current issue ETag. After a successful retry, the trail shows
the ask, your decision and the close, each with its own actor and timestamp.
If you reject the request, the issue stays open and the agent is told to stop.

---

## What you just proved

- An agent did real work under its own identity, with its own least-privilege
  credential, and every action is attributable.
- You bounded it (scopes, budget, approval gate) and interrupted it (run
  control), and both are recorded honestly — including the case where the agent
  did not answer.
- The whole thing ran on one machine, one process, one SQLite file, with no
  vendor between you and your data.

## What this does not do

Athena does not run your agent. There is no scheduler, no retry loop, no
supervision tree — if your agent crashes, Athena knows only that the claim's
lease expired and the check-ins stopped, which is exactly what it can honestly
say. Athena is where the work, the authority, and the evidence live; the runtime
is yours.

## Where to go next

- [`docs/TOKENS.md`](TOKENS.md) — scopes, minting, revocation
- [`docs/DESK.md`](DESK.md) — what `my_desk()` returns and why it is one read
- [`docs/RUNS.md`](RUNS.md) and [`docs/RUN_LEARNINGS.md`](RUN_LEARNINGS.md) — run
  identity, check-ins, replay, and how a learning becomes a runbook
- [`docs/APPROVALS.md`](APPROVALS.md) — the human-in-the-loop gate in step 6
- [`docs/AGENT_BUDGETS.md`](AGENT_BUDGETS.md) — ceilings and what happens at zero
- [`docs/VISION.md`](VISION.md) — why the loop is shaped this way
- The in-app **Field Guide** (`athena-field-guide <db>`) — the agent-side manual
