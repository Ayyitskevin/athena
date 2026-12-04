# What agents and a solo operator pay for in Athena: measured, then cut

Date: 2026-12-04. Baseline: `1d844a0` (`main`).
Status: **specified on the owner's direction of 2026-12-04: "use the rest of
the days … on improving athena. lets think empirically on how we can really
improve the project while being intentional with agents and solo operators in
the forefront." Not yet built.** Requirement IDs begin `M`. Decision IDs
continue the operator specification's, from D88. The run report is
[reports/measured-2026-12-04.md](reports/measured-2026-12-04.md).

## Why this specification

Every earlier specification measured Athena against itself: a seat's answer
against a ceiling, a run against the previous run. None asked what a solo
operator would otherwise use. The plain alternative is a folder: a `WORK.md`
with every issue, a `QUESTIONS.md`, a `CI.md` the CI appends to, and the same
agents reading and editing them. If Athena is worth running, it should beat
that folder on something an operator can see, or cost no more than it.

So this round ran real headless Claude Code sessions (`claude -p`, stream-JSON
transcripts) on the same work in both conditions, scored the result with
hidden acceptance tests, and counted what each session paid. Five experiments;
the method, raw tables and caveats are in the report.

| | What it asked | Runs |
|---|---|---|
| X1 | Eight issues (a blocker, two questions, an approval before push, a steer at midday, a crash) for two agents and Kevin, the operator, through Athena or through a folder | 3 + 3 with Sonnet seats, 1 + 1 Haiku, 1 Athena without hooks |
| X2 | A solo operator's first hour, from the README to an agent's first claim | a Sonnet and a Haiku operator |
| X3 | What Athena's reads cost as a ledger ages, 7 days to 3 years | scripted calls through the real `athena-mcp`, four ledger sizes |
| X4 | X1 on a cheaper model, and without hooks | inside X1 |
| X5 | A messier week: three agents, four issues anyone may take, one agent lost for good 45 seconds in, the operator away for two rounds | 2 + 2 |

The operator is an Opus session with Kevin's hidden decisions; seats are
Sonnet unless stated. Rounds are compressed: a "round" is one session per
agent, and Kevin checks in between some of them.

## What the evidence says

### F1. The same work lands, at a higher price

| | Athena | Folder |
|---|---|---|
| X1 issues landed and passing hidden tests | 8, 8, 6 | 8, 8, 8 |
| X5 issues landed | 12, 12 | 12, 12 |
| Steer honoured, blocker order kept, no push before approval, crash recovered | every run | every run |
| Two agents landing one issue (X5) | never | never |
| X1 seat cost / tool calls, mean | $1.54 / 133 | $1.00 / 63 |
| X1 operator cost / calls, mean | $1.80 / 77 | $0.98 / 20 |
| X5 seat cost / tool calls, mean | $1.98 / 175 | $1.52 / 92 |
| X5 operator cost / calls, mean | $1.99 / 97 | $1.32 / 31 |

A5's two misses are not about coordination: a delete built as a tombstone line
that Kevin's check passed, and TALLY-10 (see F2). Haiku seats (A3h, F3h)
landed 8 of 8 in both conditions for $0.25 and $0.24, with 180 calls against
115. Without hooks (A4nh) Athena cost the same and refused more (11 against 4
to 6).

What Athena did that the folder did not: its push let Kevin answer a question
within about a minute, mid-round; and its ready lane hands out one issue at a
time, where in FX1 a folder agent marked three pool issues `in progress` in its
first 45 seconds, died, and left the third agent idle for a round until Kevin
cleaned up. Neither changed what landed.

### F2. Athena asks the operator a round later

The issues that need Kevin's decision (TALLY-5 and TALLY-10) are where the two
conditions differ in outcome. A folder agent reads `WORK.md`, every issue in
full, and writes every question before it writes code. An Athena seat sees
titles: its session-start hook names `claim_next_ready()`, the desk's ready
lane lists key, title and priority, and the claim answers with the lease. It
learns that TALLY-10 (low priority) wants a decision only when it reaches it.

| TALLY-10's question | asked in R1 | landed by R2 |
|---|---|---|
| Folder, X1 (4 runs) | 3 | 3 |
| Athena, X1 (5 runs) | 1 | 1, and once never |
| Folder, X5 (2) | 2 | 2 |
| Athena, X5 (2) | 0 (asked in R2) | 0 (landed in R4) |

With Kevin away, a question asked one round later costs one to two rounds of
waiting. This is the one place a solo operator would see Athena lose.

### F3. Where a seat's extra turns go

Per landed issue (X1, Athena): 18.2 tool calls against the folder's 7.8;
coordination is about 11 of Athena's and 2.7 of the folder's.

| Calls per issue | | Why |
|---|---|---|
| `get_issue` + `list_issue_comments` | 2.46 | `claim_next_ready` answers with the lease only, no body and no `next`; 14 of 29 `get_issue` calls follow a claim directly |
| `get_issue_work_context` | 1.73 | read again to see CI and answers; 6.6 KB each, a quarter of it the project's conventions page, repeated every time |
| `complete_claim` | 1.27 | retries after refusals |
| `yield_claim` + `resume_claim_handoff` + `claim_issue` | 1.27 | a question costs a yield, a claim and a resume; 6 refusals in 7 runs were this order (`claim_required`, "resume the open claim handoff before completing") |
| `my_desk` | 0.86 | 3.9 KB, half of it notification groups that each repeat a whole event envelope |
| `list_notifications` + `mark_notification_read` | 0.63 | bookkeeping for notices about work the seat already holds |

10 more refusals were guessed arguments (`your_lease_generation`,
`unread_only`, `query` for `q`): the client had deferred the tool's schema.

### F4. Where the operator's extra calls go

Kevin checks a finished issue with `get_issue`, `list_issue_comments` and a
"Checked" comment, about three calls an issue, where the folder is one file.
The To check lane names the issue, who completed it and when, and nothing of
what was done. Handing Terra's work to Luna in AX1 took `offboard_agent`, four
`assign_issue` and four comments; in the folder, one edit.

### F5. What breaks as the ledger ages (X3, checked in the code)

1. **Check-ins fill up.** `athena-mcp` mints a run id per session and checks it
   in; `ATHENA_AGENT_RUN_MAX_CHECKINS_PER_AGENT` caps rows at 1,000 per agent
   and nothing prunes them (`core/agent_run_commands.py`). At about two
   sessions a day that is 14 months; an agent that restarts often reaches it
   in weeks. After it, every new session's check-in is refused with 409, unseen
   by the agent, and the operator's attention lists every healthy claim as
   `checkin_missing`.
2. **The operator's pages walk the whole trail.** Per held claim,
   `run_state._facts` plans `MAX(created_at)` over `idx_activity_kind_id`, every
   issue event in the workspace: 12 ms at a year, 38 ms at three. With three
   seats working, one open dashboard tab costs 170 ms (a year) and 657 ms (three
   years) of server time every 10 seconds; OPERATIONS.md says about 0.5 ms.
   `work_progress._stale_in_progress`, `operator_since._stalled`,
   `ready_queue.build_to_check` and the operator's `desk._last_run` also read
   history, and none is in PERFORMANCE.md's plan table.
3. **Cuts an agent cannot follow.** A seat's `list_notifications` answers
   `truncated: true, next: null` once an account has more than 200 rows.
   `get_issue_history` keeps the newest 33 to 36 items with no way back, and
   on a long issue 23 of the 36 are lease renewals. The work context's
   `recent_activity` continuation names `wait_for_events` without `after`,
   which starts at the issue's first event.
4. **A fresh session's first `wait_for_events`** with no `after` starts at the
   workspace's first event: a year-old ledger answers with year-old events and
   is 1,439 calls from now. X1 seats made that call twice in seven runs.

What stays flat from 7 days to 3 years: listings, the seat desk, `get_issue`,
claims, writes and seat-read latency.

### F6. The first hour (X2)

Both operators reached an agent's first claim. Ranked by what it cost them:
no user document for creating a project (found in OpenAPI; Haiku grepped the
source); no way to test the phone push; the hooks need an undocumented
`--config` when the MCP config is not the project's `.mcp.json`; no shell
route for "what did the agent do" (`/issues/{id}/history` is not in the
recipe); the admin token path points at the browser, and `athena-token` is
only in OPERATIONS; the anonymous-reads warning appears only in the bootstrap
log; `If-Match` on PATCH is documented only in OPERATIONS; the quickstart
hard-codes `~/athena-data`, port 8000 and `/home/you`; GUIDE against RUN
spaces, and assign against delegate, read as ambiguous.

## Principles

1. **Measured, then re-measured.** Every requirement names the measure it moves
   and the experiment that re-runs it. It is done when the re-run shows the
   move, not when the code merges.
2. **Outcomes first, then turns, then bytes.** A round the operator waits is
   worth more than any number of calls; a call saved is worth more than bytes
   saved, because a session pays per turn.
3. **Nothing new to learn.** No new tool for a seat; the listing ceilings in
   `tests/agent_day_ceilings.json` hold. Answers get fuller or shorter, not
   different in kind. A new sentence of guidance needs a recorded failure (F2
   is one).
4. **A cut says how to go on.** Any answer that leaves something out says what
   and names the call that gets it.

## Requirements

### M1. Questions go first

The seat's session-start hook text and its desk's ready lane give, for each
issue in the seat's ready queue, the opening of the issue's body (about 300
characters, clipped at a line, with `clipped` and the call that reads the
rest), so a seat sees what each queued issue asks before it claims any. The
hook adds one sentence (D89): what your queued issues need from the operator,
ask now (claim, then `yield_claim` with the question), because answers come at
the operator's next check-in; then work on the rest.

*Measure:* TALLY-10's question asked in R1: X1 Athena 1 of 5 → at least 4 of
5 runs; X5 Athena landed by R2: 0 of 2 → 2 of 2. The desk ceiling in
`tests/agent_day_ceilings.json` rises by what the openings add, with the reason
in its note, as that file asks; M5 lowers it again.

### M2. The claim answers with the work

A successful `claim_next_ready`, or a `claim_issue` that acquires (not a
renewal), answers with the issue's brief work context inline (`work`), the
same object `get_issue_work_context(brief=true)` returns, within the tool's
budget. It is fetched inside `athena-mcp` (D90), so the REST contract does not
change.

*Measure:* X1 Athena seat `get_issue` + `list_issue_comments` per issue, 2.46
→ at most 0.5; coordination calls per issue, about 11 → at most 7.

### M3. Your own question resumes with your claim

When the caller claims an issue whose open claim handoff it wrote, and the
handoff has been answered, the claim resumes the handoff in the same call
(D91): the answer carries the handoff, the reply to its question and
`resumed: true`. Unanswered, the claim still acquires, the handoff stays open
on the operator's list, and the answer says `resumed: false` with what the
question waits on. A handoff written by another
account is offered as today and resumed explicitly. `complete_claim` under an
unresumed handoff the caller wrote resumes it first instead of refusing.

*Measure:* claim and handoff ordering refusals in X1 and X5, 6 → 0;
`resume_claim_handoff` calls by the asker, about one per question → 0.

### M4. Notices that clear themselves

A seat's unread notifications about an issue are marked read when that seat
claims, comments on, yields or completes the issue (D93).

*Measure:* X1 seat `list_notifications` + `mark_notification_read` per issue,
0.63 → at most 0.1.

### M5. Read once a session

Within one `athena-mcp` process (one agent session), a project page already
returned whole in a work context comes back as a stub, `{id, title,
unchanged: true}`, naming the call that returns it whole: the same
`get_issue_work_context` with `repeat=true`, a new optional argument, since a
seat has no `get_page` (D92). A changed page comes back whole. Desk
notification groups carry their newest event compactly (verb, actor name,
time, detail text), not a whole event envelope.

*Measure:* X1 work-context bytes per read after a session's first, 6.6 KB → at
most 4.5 KB; seat desk, 3.9 KB → at most 2.5 KB; listing ceilings hold.

### M6. The operator checks finished work in one read

Each To check row carries the completion report (results with their states,
evidence and summary, as the completer wrote them), the commits CI saw for the
issue with their conclusions, and the issue's success criteria when the body
has that heading, within the desk's budget; a clipped row says so and names
`get_issue_work_context`. Checking stays a comment, as the lane defines it.

*Measure:* X1 operator Athena calls per checked issue, about 3 → at most 1.5;
operator calls per run, mean 77 → at most 50.

### M7. The check-in table never fills

At the per-agent ceiling, a new run's check-in evicts that agent's oldest
check-in rows whose runs hold no live lease, instead of refusing (D94). The
ceiling still bounds the table; a refusal happens only when every row belongs
to a run that holds a lease.

*Measure:* X3 `checkin_test.py` on the three-year ledger: 51 of 51 new
check-ins accepted (today 0 of 51), and a healthy claim reads
`reporting_recently`, never `checkin_missing`.

### M8. The operator's pages read only what they show

`run_state._facts` reads a run's facts down `idx_activity_run` (or a composite
index); `work_progress._stale_in_progress`, `operator_since._stalled`,
`ready_queue.build_to_check` and the operator's `desk._last_run` read a bounded
slice. Each is pinned with `INDEXED BY` or a key and gets a row in
PERFORMANCE.md's plan table with a plan test, as the repository already does
for its other hot statements. OPERATIONS.md's polling cost is restated from
measurement.

*Measure:* X3 `http_live.py` on the one-year ledger with three held claims:
dashboard 149 ms → at most 40; badge 42 → at most 15; attention card 128 → at
most 30. The plan tests hold after `ANALYZE`.

### M9. Every cut says how to go on

- A seat's truncated `list_notifications` names a `next` that returns the
  following page, or is not marked truncated.
- `get_issue_history` takes `before` (an event id) and its truncation names
  it; consecutive `lease_renewed` events by one holder collapse into one item
  ("lease renewed N times, last at T").
- The work context's `recent_activity` continuation names `after`, so it reads
  on from the cut, not from the first event.
- `wait_for_events` without `after` says how far behind its first event is
  (`behind: {events, oldest_at}`) and names `after` for "from now"
  (`latest_visible_event_id`) beside the `after` that continues.

*Measure:* X3 legibility checks: every truncated answer's continuation returns
new items; the one-year ledger's longest issue is readable to its start over
MCP; catching a fresh session up to now takes one call.

### M10. The first hour

`docs/QUICKSTART.md` (path B) and `docs/RUNTIME_RECIPE.md`, the two documents
both X2 operators followed, cover as shell steps an operator can paste:
creating a project (`POST /projects`), minting an admin token with
`athena-token` (and that `admin` includes every other scope), installing the
hooks with `--config` when the MCP config lives elsewhere, seeing a push
arrive (ask the agent to ask a question), reading what an agent did
(`GET /issues/{id}/history`), and that editing an issue needs `If-Match`. Port,
data directory and checkout path are variables, not `8000`, `~/athena-data` and
`/home/you`. The anonymous-reads default is in the quickstart. Assign against
delegate, and the Field Guide's `GUIDE` space against the recipe's `RUN`
space, are each one sentence where first used. `docs/TOKENS.md` says in its
first line that it is about design tokens.

*Measure:* X2 re-run with a Haiku operator: no source or OpenAPI reading;
turns, 46 → at most 30.

## Decisions

- **D88. The folder is the comparator.** A change that makes Athena dearer for
  a seat or an operator needs a measured outcome the folder does not reach.
  Reversible: a workload on which Athena wins outright resets the bar.
- **D89. Ask first is guidance, backed by what the seat can now see.** Athena
  does not guess which issues need the operator (a heuristic over prose would
  be wrong in both directions); it shows each queued issue's opening, where
  operators write "ask me", and says once to ask before building. F2 is the
  recorded failure this sentence answers.
- **D90. The claim's work context is fetched by `athena-mcp`,** not added to
  the REST claim answer. Agents reach Athena through MCP; REST clients keep
  today's contract.
- **D91. A claim by the handoff's author resumes it once it is answered.**
  Claiming again is the author's act of coming back to its answer, by the
  ready rule's definition of an answer (an act on the issue by another
  account since the yield). A claim before any answer leaves the question
  open on the operator's list: a session that claims the issue only to look
  must not withdraw it. Finishing (`complete_claim`) or asking again
  (`yield_claim`) is the author's explicit act, and resumes it answered or
  not. Another account's handoff is someone else's state, so it still needs
  reading and an explicit resume.
- **D92. Read-once memory lives in the `athena-mcp` process,** never on the
  server. A session that lost the page (compaction, a restart) gets it back
  with the call the stub names; `repeat=true` is an argument, not a tool.
- **D93. An act on an issue reads its notices.** A notification exists so a
  seat learns of something; a claim, comment, yield or completion on the issue
  shows it has.
- **D94. The check-in ceiling evicts, oldest first, among runs with no live
  lease.** A refusal the agent never sees, followed by a false alarm on the
  operator's desk, is worse than forgetting a finished session's last
  check-in. The activity log keeps the run's events either way.

## Build order and acceptance

| Lane | Requirements | Re-measured by |
|---|---|---|
| Seat turns | M1, M2, M3, M4 | X1 (two Athena runs), X5 (one) |
| Reads once | M5 | X1, X3 listing and desk |
| Operator check | M6 | X1 |
| Aging | M7, M9 | X3 `checkin_test`, legibility checks |
| Operator pages | M8 | X3 `http_live`, plan tests |
| First hour | M10 | X2 (Haiku) |

The acceptance run re-runs X1 and X5 against the built `main` with the
harness, issues, hidden tests, briefs and models unchanged, and reports before
against after in the run report. A requirement whose measure does not move is
reopened, not marked built.
