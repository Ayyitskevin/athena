# Athena for an advanced operator: what to keep, park and add

Date: 2026-11-30. Baseline: `a798906` (`main` after the habit follow-ups, #513).
Status: **specified on the owner's direction of 2026-11-30: "go with your
recs, but Athena is mainly an app meant for agentic AI use … take into account
the opinion of an advanced AI operator and what they would want from Athena."
Every decision below is reversible. Built: O1 (#515); O2 (#516); O3.1
(#517); O3.2 and O3.3 (#518); O4 (#519); O5 (#520); O6 (#521); the
closing run and its follow-ups (D85 to D87, #522).**
Requirement IDs begin `O`. Decision IDs continue the habit specification's,
from D67.

## Why this specification

The consolidation specification's subtraction step (K4) waited on usage
evidence from a live deployment, and none exists in the form it asked for. The
owner has now said what the measure is: Athena is for agents, and the person
to satisfy is an advanced operator of agent fleets, not a casual browser user.

So the question K4 asked, "has anyone used this?", becomes "would an agent, or
an operator supervising agents, reach for this?" To answer it without
anchoring on this project's own view, an independent review was asked to read
the code and documents as an advanced operator would (someone running coding
agents daily through MCP, with CI, tracing and chat integrations), and to give
a verdict per subsystem, per unprofiled tool, and on PR #442. It was given the
questions, not the author's answers. Its main factual claims were then checked
in the code:

- `full` is what an unset `ATHENA_MCP_PROFILE` means (`mcp/server.py`
  `profile_from_env`), about 120,000 characters of listing; `seat` is about
  30,000.
- The automation subsystem writes through `update_issue_as_automation`,
  `attach_label_as_automation` and `add_contributor_as_automation`
  (`aegis/issue_commands.py`), deliberately ungated and unmetered.
- `list_issues` and `search_work` both call `GET /issues`; `recent_events` and
  `wait_for_events` both call `GET /events`.
- `seat+knowledge` carries `attach_label` and not `detach_label`.
- athena-mcp checks in runs (`mcp/checkins.py`), never workers, so nothing
  heartbeats the worker registry that `request_worker_kill` addresses.
- #442 stores trace context as a suffix on an event's `detail`, which label
  undo and reported usage both parse.

## Principles

1. **Agent-first.** A feature is judged by whether an agent, or an operator
   supervising agents, would use it. A feature only a browser user reaches, with
   no agent use, is parked.
2. **Park before cut.** A parked subsystem leaves the listings and its routes
   answer 410 with a pointer; its code and tables stay for one review cycle. A
   parked subsystem still unwanted at the next review is cut.
3. **The seat pays for every word.** Nothing here adds to what a seat must
   learn. New rules need a recorded agent failure (the review's warning: the
   desk has eleven moves and the guide 611 lines, and cheaper models fail
   first). The listing ceilings in `tests/agent_day_ceilings.json` already hold
   every profile to its measured size.

## Requirements

### O1. Who sees what

**O1.1 An `operator` profile**, built on `conductor`, for the operator's own
session or a scheduled supervising agent, with an admin token. It adds the 31
tools an operator drives a fleet with, all of them today only in `full`:

- approvals: `list_approvals`, `decide_approval`, `set_approval_policy`;
- run control: `create_run_control`, `get_run_control`;
- accounts: `pause_agent`, `resume_agent`, `revoke_agent_tokens`,
  `onboard_agent`, `offboard_agent`, `set_agent_budget`, `get_agent_budget`,
  `clear_agent_budget`, `list_users`;
- the fleet: `get_fleet_active_work`, `get_agent_run_health`,
  `agent_answerability`, `get_fleet_metrics`, `list_security_events`;
- run history: `list_run_events`, `get_run_replay`, `get_run_lineage`,
  `undo_action`, `list_indeterminate_keys`, `resolve_idempotency_key`;
- shaping work: `bulk_update_issues`, `archive_issue`, `unarchive_issue`,
  `start_playbook`, `dispatch_to_icarus`, `list_dispatches`.

Agent onboarding never prints it: an agent's printed config names `seat`,
`seat+knowledge` or `conductor`, as now.

**O1.2 `detach_label` wherever `attach_label` is** (`seat+knowledge`). A
profile that can label an issue can unlabel it.

**O1.3 An unset profile is chosen from the token, and `full` only by name.**
With no `ATHENA_MCP_PROFILE`, an admin token gets `operator`, a token with
`docs:write` `seat+knowledge`, and any other `seat`: what onboarding would
print. `ATHENA_MCP_PROFILE=full` still gives everything, and so does a session
whose scopes could not be read at startup, since the scope probe fails open
and an unreachable Athena must not change which tools exist.

*Done when* an admin session with no profile lists `operator`'s tools, and
each profile's listing is held by a ceiling.

### O2. A seat keeps the protocol without remembering it

A seat is told, in the server instructions and the guide, to read its desk
first and never to end a session holding a claim. Both are prose, and prose is
what a fresh session forgets: seats skipped check-ins until athena-mcp sent
them itself (Q8.1), and a claim left held when a session ends waits for the
clock and then for recovery (the recovery specification's bad-day run, where
the session died; a session that simply stops early leaves the same thing
behind). Claude Code runs commands
at fixed points of a session (hooks), so the two rules can be kept by the
host instead of remembered by the model. Nothing here adds a rule for the
agent to learn: the hooks say what the desk already says.

What the hosts do, from Claude Code's hooks reference: a `SessionStart`
hook's plain standard output is added to the session's context (up to 10,000
characters); it fires on `startup`, `resume`, `clear` and `compact`. A `Stop`
hook fires when the agent is about to end its turn, receives JSON on standard
input with `stop_hook_active` (true when the agent is already continuing
because a stop hook blocked), and blocks by printing
`{"decision": "block", "reason": ...}`; the reason is given to the agent. It
does not fire when the person interrupts. Hooks inherit Claude Code's
environment, not the MCP server's, and get `CLAUDE_PROJECT_DIR`.

**O2.1 `athena-mcp hook session-start`** prints a short text for the session's
context: who the token is, what it holds (each live claim's key, title and
when it lapses), and the desk's first three moves, each as the call to make
and why, then one line pointing to `my_desk` for the rest. At most 1,500
characters. It reads one lean desk and writes nothing: no run, no check-in,
no cursor. It always exits 0, and says in one line when Athena cannot be
read, so a session never fails to start because of it.

**O2.2 `athena-mcp hook stop`** blocks the end of a turn while the token
holds a live claim or has an open run control from the operator. The reason
names each one with the call that settles it: `complete_claim` or
`yield_claim` for a claim (with its key), `acknowledge_run_control` then
`complete_run_control` or `decline_run_control` for a control (with its id).
When `stop_hook_active` is true it allows the stop: the agent was told once,
and blocking again could loop on something it cannot settle (the claim's
work may be truly unfinishable this session; the yield is its call). With
nothing held and nothing open, and on any failure (Athena down, token
refused, bad input), it allows the stop and says nothing on standard output:
a hook that fails must never trap a session. A lapsed claim does not block:
the clock already released it, and the next desk says how to clear it.

**O2.3 The hooks find the token themselves.** They read, in order: an
explicit `--config PATH` to an MCP config file; `ATHENA_BASE_URL` and
`ATHENA_TOKEN` in the environment; `$CLAUDE_PROJECT_DIR/.mcp.json` (the file
onboarding's printed config is pasted into); then `~/.claude.json`, the
project's own entry before the user's. The server entry read is `athena`, or
`--server NAME`. So the hooks block carries no secret and can be committed.

**O2.4 Printed beside the MCP config.** Onboarding and token minting (REST,
the cockpit and the demo) print, beside `mcp_config`, a `claude_code_settings`
block for `.claude/settings.json`: the two hooks with the absolute path of
`athena-mcp` and a 15-second timeout. The runtime recipe says where each block
goes.

*Done when* a fresh seat whose host applies the hooks, asked to end its
session while it holds a claim, settles the claim before it ends; and an
operator who pastes the two printed blocks needs nothing else.

**Checked** on 2026-11-30, before merge, with a fresh seat on the small model
and the seat set, on the acceptance run's instance, its host simulated: the
real `athena-mcp hook session-start` output went first into its context, and
when it ended its turn the real `athena-mcp hook stop` ran and its reason was
given back, as Claude Code does. The operator told it to claim its issue,
read it and stop. It did, and ended holding the claim: the guide's "never end
a session holding a claim" did not stop it. The stop hook blocked once,
naming `complete_claim` and `yield_claim`; the seat yielded with a handoff
saying what was left (not a false completion), and the next stop passed with
nothing held. Five calls, none refused. The same check found a bug: run by
hand from a shell with an open standard input, the first build waited forever
for the host's JSON, so the session-start hook no longer reads it and the
stop hook reads it with a two-second deadline.

### O3. Subtraction (K4, revised)

**O3.1 Park five subsystems**, by the verdicts below:

| subsystem | verdict | why |
|---|---|---|
| automation rules | park | admin-only, in no profile; the only writes that skip approval gates and budgets |
| outbound webhook subscriptions | park; keep the signing and pinned poster | one generic event per request, so no chat tool takes it without a relay; `/events` with a cursor is the better feed. Icarus and forge sources use the shared code |
| graph view | park; keep the `links` table | answers coordinates for a picture; backlinks answer the agent's question |
| saved filters | park | agents have `search_work` and `count_work`; a person bookmarks the list's URL |
| sprint lifecycle | park; keep `issues.sprint_id` and the `sprint:` term | time-boxes are a human ritual; agents pull from the ready queue |
| answerability | keep | the one record per agent of what was asked, answered and reversed |
| fleet metrics | keep | the one throughput number, and undo reads its facts |

What parking does, as built:

- **One list.** `core/parked.py` names each parked subsystem, why, what to use
  instead, its routes (57 of 424) and its MCP tools (19). The middleware, the
  MCP server, the loops and the cockpit all ask it. A test holds that every
  route whose path names a parked subsystem is parked, and no other.
- **The answer.** A parked route answers 410, code `parked`:
  `{detail, code, parked, instead}`, where `detail` says why, what instead,
  and `ATHENA_UNPARK=<name>`. It answers before identity, the run, the
  idempotency layer and the route, so it does no work and is the same for an
  existing id, a missing one and nobody at all (D75). A path under `/aegis`,
  `/admin` or `/mentor` answers the refused page inside the shell, headed
  "Parked", with a way back that is never itself parked; htmx gets the
  fragment.
- **The listing.** `GET /users/me` carries `parked`. athena-mcp reads it in
  the one startup whoami that reads the scopes and leaves those tools out of
  every profile: none of the working profiles carried one, and `full` lists
  129 of 148. A parked tool called by name answers the same `parked` object.
  An Athena that says nothing of parking, or cannot be read, leaves nothing
  out (D76).
- **The loops.** Webhook delivery and the automation engine do not start
  while parked, whatever their own settings say.
- **The cockpit.** The Filters, Webhooks and Automation links leave the
  navigation; the issue list loses Saved filters and Save current view, the
  projects list Sprints and Timeline, the dashboard its In flight panel of
  sprints, issue and page their Connections link, and Mission Control its
  Automation button and failures panel. Fleet attention counts a parked
  subsystem's failures as none, so one recorded before parking cannot keep
  the badge lit with a link to a 410.
- **Kept.** Issues keep `sprint_id`, the `sprint:` term, the issue page's
  placement form and `set_issue_placement`; the `links` table, backlinks and
  outgoing links; the webhook signing and pinned poster that Icarus and forge
  sources use.
- **Unparking.** `ATHENA_UNPARK` names the subsystems to serve again,
  comma-separated, or `all`. Routes and pages read it per request; the loops
  and an MCP session read it when they start. An unknown name is ignored, so
  a typo parks and never serves more. The test suite serves everything, so
  the parked code stays tested; `tests/test_parked.py` tests the default.

**O3.2 Retire what duplicates or nobody can reach**, from `full`: `list_issues`
(`search_work`), `recent_events` (`wait_for_events` with `wait=0`), `whoami`
(the desk), `my_office` (the desk), `set_issue_sprint` (`set_issue_placement`),
`search_workspace` (folded into `search`), `mark_notifications_read` (the bulk
read seats are told not to use), `query_help` and `embed_help` (become
resources), `resolve_embeds`; the inbox tuning tools (the three watch
preferences, `list_priority_notifications`, `notification_priority_summary`);
the worker registry (`worker_heartbeat`, `list_workers`, `request_worker_kill`,
`cancel_worker_kill`), unless athena-mcp is made to heartbeat its own worker;
`get_run_fork_contract`, `list_activity_runs`, `get_issue_state`; and the
tools of the parked subsystems. A retired name with a replacement answers as
it, by the mechanism `list_comments` uses (D65); one without answers that it
is retired and what to use.

As built: 22 tools left the server (`set_issue_sprint` was parked and is
retired; the parked subsystems' other 18 tools stay parked, so unparking
brings them back). `mcp/server.py` holds the two tables:

- `TOOL_ALIASES` answers seven retired names as their replacement where the
  session carries it: `list_issues` as `search_work`, `recent_events` as
  `wait_for_events` (with `wait=0` fixed, so it never long-polls), `whoami`
  and `my_office` as `my_desk`, `search_workspace` as `search`,
  `set_issue_sprint` as `set_issue_placement`, `list_priority_notifications`
  as `list_notifications`. Arguments the replacement does not take are
  refused as `invalid_arguments`, with the replacement's own `valid_arguments`
  and `next`.
- `RETIRED_TOOLS` names all 22 and what to use; any call of one that is not
  answered as its replacement (the session lacks it, or it has none) answers
  code `retired` with `retired` and `instead`.
- `query_help` and `embed_help` are the resources `athena://help/query` and
  `athena://help/embeds`, read from Athena when asked (D77).
- The 18 client methods only these tools used left `mcp/client.py`; the REST
  routes behind them stay.

**O3.3 Count tools, not routes.** athena-mcp names the tool it is calling in
a header and the request log records it, so the next review reads which tools
were called. Routes cannot say: duplicate tools share them, and the startup
scope probe reads `/users/me` on every session.

*Done when* `full` lists at most 110 tools and the tool log shows a session's
calls by name.

As built: 126 tools are declared and `full` lists 108 on a default install.
athena-mcp sets a context variable around each tool call, and every request
made meanwhile carries `X-Athena-Tool: <tool>`; the request log line gains
`tool=<tool>` after `actor=` (`-` for a request from anything else). The tool
named is the one that ran, so a retired name answered as its replacement
logs the replacement. Only a tool name is logged (D78).

### O4. What needs the operator reaches them

**O4.1 A push for what blocks agents**: approvals waiting, questions to the
operator, run controls unanswered, leases lapsed, each sent once, as plain
text with a link, to an ntfy topic or a Slack-compatible incoming-webhook URL
the operator configures. The signals are `fleet_attention`'s.

- **What is pushed.** Four rows of the ranked attention queue, read as the
  operator (the lowest-numbered live administrator): `pending_approval`
  (an approval waits), `awaiting_input` (an agent asked the operator a
  question), `run_control_unread` (a steer or stop expired before the agent
  read it) and `claim_needs_attention` when its reasons include
  `lease_expired` (a claim lapsed). A missed check-in alone is not pushed: it
  is not a decision, and on a busy fleet it is most of the queue.
- **Each once.** A row is sent once per (signal, source, freshness): an
  approval asked again, or a question asked again, is a new row and is sent
  again. What was sent is kept in `operator_pushes` (migration 0098). A send
  that fails is not kept, so the next pass tries it again; the failure is
  logged once per pass, without the URL.
- **Never a flood.** A pass with more than five new rows sends one message
  that counts them by kind and links the dashboard's attention card, and keeps
  every row as sent. So configuring the push on a fleet with a backlog sends
  one message, not two hundred.
- **The message.** A title ("Athena: approval waiting") and one line: the
  row's own reason, then a link made from `ATHENA_PUBLIC_BASE_URL` and the
  row's cockpit path (the path alone when the base is unset).
  `ATHENA_NOTIFY_FORMAT=ntfy` (the default) posts the line as the body with
  `Title`, `Click` and `Tags: athena` headers; `slack` posts
  `{"text": "<title>: <line> <link>"}`, which Slack, Mattermost, Discord's
  `/slack` endpoint and most chat relays take.
- **The wire.** The webhook subsystem's poster: the host is resolved and
  checked once and the connection pinned to that address, redirects are
  refused, and a private address needs `ATHENA_EGRESS_PRIVATE_HOSTS`, as a
  webhook receiver does. The push is not part of the parked webhook
  subsystem: it posts to one URL the operator set, never to a subscription.
- **The loop.** A third background loop, `operator push`, runs while
  `ATHENA_NOTIFY_URL` is set, every `ATHENA_NOTIFY_INTERVAL` seconds (60), in
  the one process that holds the loops' lock (H13).

**O4.2 `/metrics`** in the OpenMetrics format, with the same counts, for an
operator whose alerting lives in Prometheus and Grafana.

- `GET /metrics` answers `application/openmetrics-text; version=1.0.0`: the
  attention card's counts as the gauge `athena_attention{signal="..."}`, their
  sum as `athena_needs_you` (the cockpit's figure), the parked subsystems as
  `athena_parked{subsystem="..."}` (1 parked, 0 served), and
  `athena_build_info{version="..."} 1`; then `# EOF`.
- A scraper presents `Authorization: Bearer <ATHENA_METRICS_TOKEN>`, a secret
  that reads this route and nothing else (D80); an administrator's token also
  reads it. Anyone else is answered 401, or 403 for a token that is not an
  administrator's.
- The route reads what the attention card reads; it writes nothing and opens
  no lock.

*Done when* an approval an agent asks for reaches the configured topic once
within one interval, a burst of a hundred reaches it as one message, and
Prometheus scrapes `/metrics` with the metrics token.

### O5. Trace context, rebuilt

#442's successor. It keeps #442's validation, its rule of dropping a malformed
value rather than refusing the write, and its rule that a trace grants
nothing, and changes where the trace lives and who can use it:

- stored in a side table beside the event, as `activity_event_facts` is, never
  in `detail`;
- `trace_id` on `/events` and `wait_for_events`, and a `trace_id` filter to
  come back from a trace;
- `ATHENA_TRACE_URL_TEMPLATE` turns it into a link on the issue activity, run
  and lineage pages;
- athena-mcp takes `TRACEPARENT` and `TRACESTATE` from its environment as the
  session's default, which also covers its background check-ins.

As built:

- **Validation** is #442's `core/trace_context.py`, unchanged in what it
  accepts and drops; its detail-suffix half (`attach`, `split_detail` and the
  two template filters) is gone, so no reader of `detail` sees through
  anything. The request edge (`RunContextMiddleware`) sets the trace for the
  request, beside the run headers, and resets it after.
- **Storage** is `activity_event_traces` (migration 0099): one row per native
  event recorded under a valid trace (event id, trace id, `traceparent`,
  `tracestate`), written by the single event writer in the event's
  transaction after every gate. Triggers refuse a row for imported history and
  any update or delete, as 0086's facts table does. Not attested by the chain,
  as the facts are not.
- **The feed.** `EventOut.trace_id` is present only on a traced event, so an
  untraced one reads exactly as before and a seat pays for it only when it
  traces. `GET /events?trace_id=` narrows to one trace (32 lowercase hex,
  anything else 422), within the caller's own visibility. The filter is a REST
  parameter, not a new `wait_for_events` argument (D81).
- **The pages.** With the template set, the issue page's history, the run
  explorer and the lineage page link each traced event ("trace") into the
  tracing UI; the rows elsewhere are unchanged. The template must be an
  http(s) URL containing `{trace_id}`, or Athena does not start.
- **athena-mcp.** `TRACEPARENT` and `TRACESTATE` in its environment become
  headers on every request the session sends, check-ins included; a malformed
  one is said on standard error by name and not sent. #442's per-call `_meta`
  forwarding is not carried over (D82).

### O6. CI results on the claim

Forge sources accept check-suite and workflow-run events, and the work
context and a `work.to_check` row show the newest result for the issue's
commits. Today "done" is only what the agent reports.

As built:

- **The events.** A registered GitHub source also takes `workflow_run` and
  `check_suite`. One lands on the issues its head branch, its head commit's
  message, or a workflow run's title names, by the push rule (a real project
  key and a real issue). GitHub Actions' own check suites are ignored: their
  workflow runs report the same runs under each workflow's name (D84). A
  result with no readable commit is malformed (422); one naming no issue is
  counted as unmatched.
- **The state.** Pending until the source says completed, then its
  conclusion folded into `success`, `failure` (also `timed_out`,
  `startup_failure`), `cancelled` or `neutral` (`skipped`, `stale`, an
  unknown one); `action_required` is pending.
- **Kept as state, not history (D83).** `forge_check_results` (migration
  0100): one row per issue, source, check and commit, the newest result the
  source stated. A report dated earlier by the source's own `updated_at`
  replaces nothing, so a late delivery cannot turn a failure back to
  pending; at the same time a finished result replaces a pending one only.
  The trail does not grow, and no source deletion removes a result.
- **The newest commit** is the one whose first result arrived last, so a
  rerun of an older commit does not take its place.
- **The work context** gains `ci`, present only when a source reported one:
  the commit's checks combined (failure, then pending, then cancelled, then
  success, then neutral), the commit, branch and source, each check (failing
  first) with its state, link and time, bounded to 10 with the total, and a
  `meaning` the glossary serves (lean drops it; brief leaves the block out).
  The browser preview shows it as a panel with a chip per check.
- **The to-check row** gains `ci`: the combined state, the commit and the
  source. The desk's next move for it says "its CI says failure on
  9f1c2e3d4a5b".
- **Nothing decides from it.** A failure moves no status, reopens nothing
  and refuses no completion; a success closes nothing.
- **Forge text is marked as data.** A check's name, branch and link are
  written by whoever controls the forge, so `ci` and each check carry
  `authored_by: null`, as an imported event does (A10). The to-check row
  carries none of that text: a state, a commit and the source's name.

*Done when* a workflow run on an issue's branch shows on its work context and
on the to-check row of whoever answers for it, and a late in-progress report
cannot replace a finished one.

## The closing run (2026-12-01)

A fresh seat (Sol, with the hooks) worked two issues on a fresh instance with
every operator feature on, a stand-in forge reporting CI on each push, and a
fresh operator session (Kevin's, administrator token, no profile) dealing with
what waited on him. The report is
[`reports/operator-run-2026-12-01.md`](../reports/operator-run-2026-12-01.md).

O1 to O5 held: the operator session listed the operator set and the seat the
seat's; the seat's question reached the operator's topic once, within
seconds; `/metrics` read the card's counts for the scrape token alone; every
tool call was named in the request log; every write of the seat's carried its
trace. O6 did not, until three follow-ups:

- **The seat closed its own work** (`close_status: done`, as `complete_claim`
  allows), so neither completion reached the operator's to-check lane, the
  one desk row with CI. The operator checked through the issue, its history
  and the clone, and said "Athena gave me no visible way to read the CI
  result". In the packet `ci` came last, at character 9,626 of 10,044.
- **D85.** Closing your own work is not checking it: a completion its
  completer closed stays on the to-check lane of whoever answers for it,
  marked `closed`, for 7 days unless one of them comments that it is checked
  or reopens it; the completion names them (`to_check_by`) and says so.
- **D86.** CI where a checker reads it: `ci` follows `project` in the work
  context, and the brief packet and the issue read carry its verdict.
- **D87.** A question another account has answered is marked `answered` on
  the answerer's desk and is no longer a next move: in the run the operator's
  desk still asked him a question he had answered.

**Checked** with a fresh operator session on the same instance, restarted on
the follow-ups: its first two moves were the two closed completions, each
naming what CI said; it read `ci` at character 2,513 and 2,620 of the
packets, checked both, and its comments took them off the lane. Six calls,
none refused.

## Considered and not done

- **Cutting answerability or fleet metrics.** Both are what an operator
  supervises with.
- **Deleting parked code now.** Parked for one cycle first (D70).
- **Printing `operator` to agents.** An agent with the operator's tools could
  approve its own requests; the profile is for the operator's own session.
- **Response budgets for `operator`.** Its tools answer as their REST routes
  do, as `full`'s do; a budget follows if an operator session floods.

## Compatibility

- O1.3 changes what an unset profile means. A hand-written config with an
  admin token and no profile gets `operator`, not `full`; naming `full` keeps
  everything. Printed configs already name a profile and are unchanged.
- O1.1 and O1.2 add a profile and one tool to `seat+knowledge`.
- O3 removes tools from `full` and parks routes (410 with a pointer). Retired
  names with a replacement still answer. Tables stay.
- O4 to O6 add.

## Decisions

- **D67.** Agentic use is the evidence for subtraction, on the owner's
  direction of 2026-11-30; it replaces D40's wait for deployment evidence. A
  subsystem no agent profile reaches, and that an operator of agents would
  not reach for, is parked. To reverse: unpark.
- **D68.** `operator` is built on `conductor` and never printed by agent
  onboarding.
- **D69.** An unset profile is chosen from the token's scopes; `full` only by
  name. To reverse: `profile_from_env` returns `None` again.
- **D70.** To park is to hide from the listings and answer 410 with a pointer,
  keeping code and tables for one review cycle.
- **D71.** A retired tool name with a replacement answers as it.
- **D72.** Trace context lives in a side table, never in `detail`.
- **D73.** The stop hook blocks once per stop and fails open. To make it
  stricter: block while `stop_hook_active` too (Claude Code caps a run of
  stop-hook continuations at eight).
- **D74.** The hooks read the token from the MCP config already on disk, so
  the printed hooks block has no secret.
- **D75.** A parked route answers 410 before identity, to anyone, so it says
  nothing about the object a path names; hidden still reads as missing on
  every served route.
- **D76.** athena-mcp leaves out what the server says is parked, read with
  the scopes in one startup whoami, and fails open like the scopes: the 410 is
  the boundary, the listing is ergonomics.
- **D77.** A vocabulary a session reads once is a resource, not a tool: it
  costs no listing on every call. Read from the server when asked, so it is
  the server's parser that answers.
- **D78.** The tool header is a label, not a credential: the request's account
  is decided as before, and the log keeps the header only when it is a tool
  name (lowercase, digits and underscores, at most 64), so it cannot break or
  carry text into the line.
- **D79.** The push reads the queue as the operator (the lowest-numbered live
  administrator) and keys each row by signal, source and freshness. A backlog
  is one counted message. To make it louder: push the `medium` rows too.
- **D80.** `/metrics` takes a scrape secret that authorizes that route alone,
  so a monitoring system never holds an administrator's token; an
  administrator's own token also reads it.
- **D81.** Coming back from a trace is the operator's move, so the
  `trace_id` filter is on `/events` (and a tracing UI's link to it), not a new
  argument on the seat's `wait_for_events`: the seat's listing does not grow.
- **D82.** athena-mcp traces the session, from its environment, not each
  call: a client that sets trace metadata per call is rare, and the session
  default also covers the check-ins it sends on its own.
- **D83.** A CI result is state, not history: each check's newest result per
  commit is kept and shown, and the trail does not grow, because a run
  reports three times and a push starts a dozen checks. To make it history:
  land completed results as imported trail rows too.
- **D84.** A GitHub Actions run is read from its workflow-run event, never its
  check suite, which names only the app; another CI app is read from its
  check suite.
- **D85.** A completion its completer closed is still checked: it stays on
  the to-check lane of whoever answers for it, marked `closed`, for 7 days
  unless one of them comments or reopens it. Revises habit D59's "left open".
  To reverse: the lane reads open issues only again.
- **D86.** What CI said goes where a checker reads: up front in the work
  context, and as a verdict on the brief packet and the issue read.
- **D87.** A question another account has answered is marked on the
  answerer's desk and is no next move; only its asker's resume closes it.

## Delivery

One pull request per group, merged when hosted CI is green and the local
product gate passes on its head:

1. this specification and O1;
2. O2;
3. O3, in two: the parks, then the retirements and the tool log;
4. O4;
5. O5;
6. O6.

Then a short run with fresh agents, as for the habit follow-ups: a seat with
the hooks, and an operator session supervising it.
