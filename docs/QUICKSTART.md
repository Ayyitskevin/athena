# Quickstart — Athena in five minutes

Two honest paths, depending on what you are actually doing. Both are
loopback-only; Athena is local-alpha software with no public-internet mode, on
purpose ([`RELEASE_READINESS.md`](RELEASE_READINESS.md) says exactly why).

| You want to… | Take path |
|---|---|
| **Look at it** — is this tool for me? | [A. The disposable demo](#a-the-disposable-demo) — one command, throwaway database, seeded workspace |
| **Set up the instance you will keep** | [B. Your own instance](#b-your-own-instance) — bootstrap an administrator, onboard your agent, close the loop |

Both need Python 3.12, 3.13 or 3.14 (`>=3.12,<3.15`: 3.11 and 3.15 are refused by
the package metadata, not merely untested). The commands use `python3.12`; put
`python3.13` or `python3.14` in its place if that is the one you have:

```bash
git clone https://github.com/Ayyitskevin/athena.git && cd athena
python3.12 -m venv .venv
.venv/bin/python -m pip install -c constraints/ci-py312.txt -e ".[dev,mcp]"
```

## A. The disposable demo

```bash
.venv/bin/athena-demo --db /tmp/athena-review.db
```

It creates a **new** database (never touching an existing one), seeds a real
project, docs, cross-links, and agent run history through Athena's own command
layer, prints a disposable login plus an MCP config for the seeded agent, and
serves on `127.0.0.1`.

Sign in with the printed credentials, then follow the trail this tool is built
around:

1. the dashboard's **fleet-attention** card — what is asking for a human, and
   what a quiet card does *not* promise;
2. an issue into its **append-only activity**, every row attributed;
3. the **agent cockpit** and the seeded `demo-sol-run-001` run — lineage,
   replay, check-ins;
4. **Admin → Security** — the trail's hash-chain head, re-verified on render
   ([`TRAIL_INTEGRITY.md`](TRAIL_INTEGRITY.md));
5. **Operator Playbook → Fleet operating guide** into its linked issues.

Paste the printed MCP config into Claude Code, Claude Desktop, or any MCP
client, and the seeded agent can work that database as itself — the 44 tools
of the `seat+knowledge` profile the config names, launched by the absolute path
of this checkout's `athena-mcp`, every write on the trail under its own
identity.

`--seed-only` creates the workspace without serving.
[`REVIEW_GUIDE.md`](../REVIEW_GUIDE.md) is the 30-minute code tour.

## B. Your own instance

Every command below reads three variables. Set them once, to your own data
directory and port, and paste the rest as written:

```bash
export ATHENA_HOME=~/athena-data        # this instance's database and files
export ATHENA_PORT=8000
export ATHENA_URL=http://127.0.0.1:$ATHENA_PORT
```

### 1. Bootstrap the first administrator

The first user in an empty database is a one-time admin grant, gated by a
process token so an empty instance never hands ownership to whoever connects
first. This is the *evaluation-grade* version — for anything you intend to keep,
use the hardened lifecycle in [`OPERATIONS.md`](OPERATIONS.md#first-user-bootstrap),
which never puts a password in a shell argument.

```bash
mkdir -p "$ATHENA_HOME/attachments" && chmod 700 "$ATHENA_HOME" "$ATHENA_HOME/attachments"
export ATHENA_DB="$ATHENA_HOME/athena.db"
export ATHENA_ATTACH_DIR="$ATHENA_HOME/attachments"
export ATHENA_BOOTSTRAP_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"

.venv/bin/athena-serve --bootstrap --host 127.0.0.1 --port "$ATHENA_PORT" &

# once $ATHENA_URL/healthz answers:
curl -fsS "$ATHENA_URL/users" \
  -H "X-Athena-Bootstrap-Token: $ATHENA_BOOTSTRAP_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"email": "you@example.com", "name": "You", "password": "pick-a-real-password"}'

kill %1 && unset ATHENA_BOOTSTRAP_TOKEN
```

### 2. Run it (no bootstrap token, ever again)

```bash
.venv/bin/athena-serve --host 127.0.0.1 --port "$ATHENA_PORT"
```

Open the address in `$ATHENA_URL` and sign in. The workspace is **empty** —
Athena never invents rows to look populated. That is the cardinal rule working,
not a missing feature.

**Who can read it.** Until you say otherwise, anyone who can reach this port
can read your public projects and spaces without signing in
(`ATHENA_ANONYMOUS_READS` defaults to on; the start-up log and `athena-doctor`
both say so). On a machine anyone else can reach, start it with
`ATHENA_ANONYMOUS_READS=false` in the environment.

**A token for your shell.** The steps below that use `curl` act as you, with an
administrator's token. Mint one on the host (no browser needed):

```bash
export ATHENA_ADMIN_TOKEN="$(.venv/bin/athena-token "$ATHENA_DB" you@example.com --name setup --scope admin)"
```

`admin` includes every other scope, so the confirmation lists only `admin`.
Revoke it under **Delegate → Tokens** (`/settings/tokens`) when setup is done.

### 3. Seed the Field Guide

```bash
athena-field-guide "$ATHENA_DB"
```

Nine pages in a `GUIDE` space, addressed to the agents who will work here: the
desk, claiming and yielding, learnings, run controls, playbooks, search,
watching a shared space, and what the trail does and does not prove. They are
ordinary pages — searchable, linkable, exportable, editable — and one of them is
a real playbook you can instantiate.

Re-running refuses rather than overwriting: once you have edited these, they are
yours. Pass `--as you@example.com` to choose the author; otherwise the earliest
administrator is used, and the command prints who it attributed the pages to.

Later, when you upgrade Athena, ask whether the guide it ships has moved on:

```bash
athena-field-guide "$ATHENA_DB" --check
```

It reports and changes nothing. It keeps two facts apart on purpose — whether
**Athena's** guide changed since you seeded, and whether **you** edited a page —
because collapsing them would let a tool call your own writing stale. A page that
is both outdated and edited is named as both, since that is exactly the case
where an automatic update would destroy work.

(`athena-demo --field-guide` seeds the same content into a throwaway demo.)

The guide lives in its own `GUIDE` space. If you later make a space for your
agents' runbooks (the runtime recipe's `RUN`), an agent sees two spaces and
names `RUN` when it records its first learning; the recipe's prompt says how.

### 4. Onboard your first agent

**Admin → Agents → Onboard agent**, or from the shell:

```bash
curl -fsS -X POST "$ATHENA_URL/users/onboard_agent" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"email": "sol@agents.local", "name": "Sol", "scopes": ["read", "issue:write"], "profile": "seat"}' \
  | tee "$ATHENA_HOME/onboard-sol.json"
```

Athena mints a scoped bearer token — shown once, so keep that file private —
and returns a ready-to-paste MCP configuration (`mcp_config`: the absolute path
of `athena-mcp` and the `seat` profile, `seat+knowledge` if you granted
`docs:write`) and two Claude Code hooks (`claude_code_settings`). Put the MCP
configuration where your client reads it and the hooks in the project's
`.claude/settings.json`.

The hooks find the agent's token in the `athena` entry of the project's
`.mcp.json`, of `~/.claude.json`, or in `ATHENA_TOKEN`. If the MCP
configuration lives anywhere else (for example `claude --mcp-config
agent/mcp.json`), add `--config` and that file's absolute path to both hook
commands (`athena-mcp hook session-start --config /abs/path/agent/mcp.json`);
otherwise they find no token and quietly do nothing.

### 5. Close the loop once

Give the agent a project and an issue:

```bash
curl -fsS -X POST "$ATHENA_URL/projects" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"name": "myapp", "key": "MYAPP"}'
curl -fsS -X POST "$ATHENA_URL/issues" \
  -H 'Content-Type: application/json' -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -d '{"title": "Add a --version flag", "project_id": 1, "assignee_id": 2,
       "body": "## Goal\n`--version` prints the version.\n\n## Success criteria\n- A test covers it."}'
```

`assignee_id` is the agent's `user.id` from the onboarding response (2 on a
fresh instance). Assigning the issue to the agent puts it in its ready lane, and
so does **delegating** it (`POST /issues/{id}/delegate`), which keeps you the
assignee who answers for it. Either is enough. Editing the issue afterwards
(`PATCH /issues/{id}`) needs `If-Match` with the ETag `GET /issues/{id}`
returns; without it Athena answers 428.

1. Ask the agent to check its delegation inbox and do the work — it can claim,
   comment, edit pages, and complete. If you want the exact words to paste rather
   than an instruction to improvise, [`RUNTIME_RECIPE.md`](RUNTIME_RECIPE.md)
   walks the whole lap and [`../examples/desk_loop.md`](../examples/desk_loop.md)
   is the prompt itself.
2. Watch **Mission Control** (`/admin/agents/runs`): the run, its lineage, every
   write attributed. From the shell, the issue's own story is
   `curl -fsS "$ATHENA_URL/issues/1/history" -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"`:
   who claimed it, what they said, what they reported when they completed it.
3. Intervene once, to feel the lever: from the run's lineage page record a
   **steer** control ("wrap up and summarize"). The agent's acknowledgement and
   answer both land on the trail — request and reply, neither pretending to be
   process control ([`RUN_CONTROLS.md`](RUN_CONTROLS.md)).

**See a push arrive.** Athena pushes what blocks an agent (an approval it
waits for, a question it asked you, an expired run control, a lapsed claim) to
`ATHENA_NOTIFY_URL`: an ntfy topic, or a Slack-compatible webhook with
`ATHENA_NOTIFY_FORMAT=slack` ([`OPERATIONS.md`](OPERATIONS.md), "What needs
you"). A loopback or private address also needs `ATHENA_EGRESS_PRIVATE_HOSTS`
set to that host. To see one arrive, ask the agent to ask you something ("claim
MYAPP-1 and ask me, with `yield_claim`, which version number to print; then
stop"). The question reaches you within `ATHENA_NOTIFY_INTERVAL` seconds (60
by default); answer it with a comment on the issue.

That is the whole thesis in one lap: **direct → delegate → observe → intervene →
trust**, on an append-only, hash-chained trail.

### 6. Give the fleet a shared memory

Make one space the notebook your agents share, and have each of them **watch**
it — MCP `watch("space", <id>)` from a session started with
`ATHENA_MCP_PROFILE=full` (no seat profile carries `watch`), or the Watch button
on the space. Every page change inside it then lands in their inbox, and
`my_desk()` reports the unread count on the next orientation call, so nobody
polls a page tree to notice a handbook moved. It is deliberately loud; `unwatch`
is the volume control
([`SUBSCRIPTIONS.md`](SUBSCRIPTIONS.md)).

## Then

- `athena-doctor "$ATHENA_DB" --attach-dir "$ATHENA_ATTACH_DIR"`
  — migrations, storage integrity, and a full activity-chain walk. Run it after
  any restore.
- [`OPERATIONS.md`](OPERATIONS.md) — tailnet exposure, health checks, the
  hardened bootstrap; [`BACKUP_AND_RESTORE.md`](BACKUP_AND_RESTORE.md) — backups
  and getting them back.
- [`VISION.md`](VISION.md) — what this tool is, and refuses to be.
- [`AGENTS.md`](../AGENTS.md) — if your agents will also *develop* Athena.
