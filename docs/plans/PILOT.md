# The pilot: two to three weeks of real work

Every finding so far comes from simulated runs of about ten sessions. The pilot
is the evidence they cannot give: does Athena hold up when you use it for your
own work, and which parts does anyone reach for? At its end the same report
decides what is pruned. Started on the owner's direction of 2026-12-01 ("go with
your recs"); the plan behind it is the closing section of the operator run's
report ([`reports/operator-run-2026-12-01.md`](reports/operator-run-2026-12-01.md)).

## Set it up once

1. **Your own instance**, on the machine you work on:
   [`QUICKSTART.md`](../QUICKSTART.md) section B (bootstrap the first
   administrator, then run it normally). Keep `athena-serve`'s output in a file
   for the whole pilot, appending: `athena-serve ... >> ~/athena-pilot/serve.log 2>&1`.
   That log is half of the evidence (every request names the tool that sent it).
2. **Your phone.** Install the ntfy app and subscribe to a topic, then set
   `ATHENA_NOTIFY_URL=https://ntfy.sh/<topic>` before starting Athena
   ([`OPERATIONS.md`](../OPERATIONS.md), "What needs you: a push, and
   /metrics"). On ntfy.sh anyone who knows the topic name can read it, and a
   push carries an issue title or an agent's question: use a long random name,
   or a Slack incoming webhook (`ATHENA_NOTIFY_FORMAT=slack`), or a self-hosted
   ntfy.
3. **One or two agents.** For each: Admin, Agents, Onboard, with the `seat`
   profile. Paste both printed blocks into that agent's Claude Code project:
   the MCP config and the hooks block
   ([`RUNTIME_RECIPE.md`](../RUNTIME_RECIPE.md) section 3). Give the project a
   description that says where its repository is and how it is tested; agents
   read it first.
4. **Backups.** Matched database and attachment backups, and `athena-doctor`
   once a day ([`OPERATIONS.md`](../OPERATIONS.md)).

Not in the pilot: CI results from github.com. A public forge cannot reach an
Athena on your tailnet, and that shape is not supported
([`FORGE.md`](../FORGE.md)). If your forge is self-hosted on the tailnet,
register it as a source; otherwise this part waits.

## Each day

- File real work as issues, with the six headings the issue template gives
  (goal, context, inputs, action, format, success criteria). Assign each to an
  agent.
- Act on what reaches your phone: questions, approvals, lapsed claims.
- Open the dashboard once a day. Its **To check** panel is finished work
  waiting for you, with what CI said when a forge reported it, including work
  an agent closed itself: check each, then comment that it is checked or
  reopen it with what is missing.
- When something is confusing, slow or wrong, file it as an issue labelled
  `pilot`, one line is enough. That list is the other half of the evidence.

## At the end

Run the report against the pilot's database and its log:

    python scripts/prune_evidence.py ~/athena-pilot/athena.db --log ~/athena-pilot/serve.log

It lists, per subsystem, what was written and when, and from the log every tool
called (how often, how often refused, by how many accounts), each profile's
tools nobody called, and whether anything asked for a parked subsystem. Bring
it and the `pilot` issues to the next session. The decisions it feeds:

| Question | Decided by |
|---|---|
| Delete a parked subsystem's code? | Nothing asked for it (0 parked requests) and you never needed `ATHENA_UNPARK`: delete it (D70's one cycle is over). |
| Is the operator profile right? | It was cut on 2026-12-09, ahead of the pilot, to the 17 tools operator sessions called in 29 measured runs, 19 levers for a bad day and four they point at: 40 tools. The pilot checks that cut: a tool you reached for and did not have (you set `ATHENA_MCP_PROFILE=full` to get it) goes back in, and a lever you never touched is a candidate to leave. |
| Retire a seat tool? | Never called in the pilot and in none of the earlier studies. |
| Reword something? | A tool refused in more than one call in twenty, or a `pilot` issue about it. |

A tool nobody called in two weeks is a candidate, not a verdict: weigh what
work the pilot saw.
