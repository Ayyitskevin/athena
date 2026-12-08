# What agents and a solo operator pay for in Athena: measured, then cut

Date: 2026-12-04. Baseline: `1d844a0` (`main`).
Status: **built in two rounds, on the owner's direction of 2026-12-04: "use
the rest of the days … on improving athena. lets think empirically on how we
can really improve the project while being intentional with agents and solo
operators in the forefront." M1 to M10 were built and re-measured; their
acceptance runs met M1 and missed most of the turn targets, so a second round
(N1 to N5) was built from those runs' transcripts and re-measured. What moved
and what did not is under [Acceptance](#acceptance-what-moved). A third round
(P1 to P4, 2026-12-07) took the operator's remaining extra calls from the
same runs' transcripts; its results are under
[Acceptance, round three](#acceptance-round-three).** Requirement IDs begin
`M`, the second round's `N`, the third's `P`. Decision IDs continue the operator
specification's, from D88. The run report is
[reports/measured-2026-12-04.md](../reports/measured-2026-12-04.md).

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
- **D95. A session is sent its project's rules once, with its first claim.**
  Over MCP the brief work context carries the project's description and
  pages, and `athena-mcp` sends them whole until the session has them and a
  stub after, by the read-once memory of D92, which the read and the claims
  now share. REST's `brief=true` does not change; `rules=true` beside it is
  what `athena-mcp` reads. Recorded failure: once the claim answered with the
  work (M2), seats stopped reading the full work context, and the conventions
  page reached them nowhere.
- **D96. The openings of one ready lane share a budget.** 3,000 characters
  together, 1,000 at most each and never less than the 300 each had: half of
  what a full lane of twenty already took. A short queue's bodies arrive
  whole; a long one is as it was. Recorded failure: seven of the eight
  measured bodies were over 300 characters, and seats read them with
  `get_issue` before they asked or claimed.
- **D97. A notice says what happened in words when the event has none.** A
  comment's event keeps its text on the issue, so its notice carries the
  comment's first 200 characters, read when the inbox is, never stored in
  the trail. Notices stay signals: a desk's moves never name one, and the
  session-start hook is what tells a session with nothing asked of it that
  it can mark them read and end.
- **D98. A To check row shows what its checker said on it.** The reader's
  own newest three comments, beside the completer's note: a check compares
  the work with what the checker answered or changed as much as with the
  body, and a session with no memory does not know what it said. Round two
  left them out on the grounds that the reader wrote them; the operator then
  opened each such thread to read them (17 of 57 thread reads in three runs).
- **D99. The lane's characters go where they are needed.** A row that needs
  less than an equal share of the 8,000 takes what it needs and leaves the
  rest to the rows that need more; the total does not grow, so the desk
  still fits the MCP budget beside the other lanes.
- **D100. The desk says what its empty lanes cover.** The other side of To
  check (what was answered this week, and how) is a lane, and the idle move
  says how many it holds; an administrator's desk carries the approval
  queue and its idle move says nothing in it waits. An empty desk read as
  "nothing I was shown", so the operator went looking.
- **D101. A push waits for the one before it.** Two minutes after a push,
  nothing else is pushed; what still waits then goes, and a question
  answered meanwhile never does. The first push is never delayed. With the
  default 60-second pass most questions asked together already share a
  pass; the hold makes it so for any interval and any timing.

- **D102. Work shows what waits on it.** A work context's `blocks` carry
  the opening of each open issue the read issue blocks, from the ready
  lane's own budget and rule. An Athena seat sees one issue at a time where
  a folder agent sees the whole list, so what a later issue needs of this
  one reached it only as a title.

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

## Round two: what the first acceptance runs showed

The first acceptance runs (X1 twice, X5 once, on `b4d3af6`) landed the same
work and asked TALLY-10's question in round 1 every time. A seat still made
about as many calls as before, the operator as many or more, and one thing was
worse. The transcripts gave the reasons; each is a requirement here, measured
by the same harness.

**A regression.** A claim now answered with the work (M2), so seats stopped
reading the full work context, the only place the project's conventions page
reached them. Before the build, 23 of the 24 seat sessions that committed had
been shown that page; after it, 2 of 4, 2 of 4 and 1 of 5. The page says to
commit under the seat's own name; commits under the harness's default author
rose from 1 in five runs to 2, 3 and 9.

**Four patterns.**

1. *Reading before asking.* Openings were cut at 300 characters and the bodies
   ran 268 to 698, so a seat read its queued issues with `get_issue` (3, 6 and
   5 calls a run before its first claim) before it asked anything.
2. *Reading before claiming.* For a seat's own answered question the desk and
   the hook named `get_issue_work_context` (6.5 to 9.5 KB), and the claim that
   followed answered with the work again: 5, 5 and 2 such reads a run.
3. *Idle sessions.* A session with nothing to do made 8 to 10 Athena calls
   in X1:
   the desk, the inbox, each thread a notice named (a comment's notice said
   only that someone commented), and a `mark_notification_read` for each.
4. *The operator's check.* `get_issue` and `list_issue_comments` were 35, 24
   and 46 of the operator's 68, 56 and 95 Athena calls. The To check row gave
   the success criteria, which often read "the rules above hold", and most
   completions carried no report (7 of 11 in one run).

### N1. A claim's work carries the project's rules, once a session

Over MCP the brief work context (a claim's `work`, and
`get_issue_work_context(brief=true)`) carries the full packet's `project`
block. `athena-mcp` sends it whole until the session has been sent its
description and every page whole, then one stub that names the call that sends
it again; the read and the claims share that memory (D95). A changed page or
description is sent again. A claim's budget is half the read's, so rules too
long for it give up their page bodies first, and the cut names the brief read.

*Measure:* seat sessions that commit having been shown the conventions, 2 of 4
and 2 of 4 → all; commits under the default author, 2, 3 and 9 → 0.

### N2. A To check row is the whole check

Each row carries the issue's body where it carried the success criteria (a
body that must be cut gives way to them), the completer's newest comment as
`note`, and `more_comments`: how many other comments on the issue the reader
did not write. A row that is not clipped makes the desk's move
`comment_on_issue`. A question asked of the reader that is marked `answered`
carries the newest reply.

*Measure:* operator `get_issue` + `list_issue_comments` a run, 35 and 24 (X1),
46 (X5) → at most 10; operator calls a run, 87 and 75 → at most 60.

### N3. An answered question leads to the claim

The desk's move for the reader's own answered question is `claim_issue` with
the tag the ready lane shows for the issue. That claim resumes the handoff and
answers with the replies (D91) and the work (M2), so nothing is read first.

*Measure:* seat work-context reads before a claim, 5 and 5 (X1) → at most 1.

### N4. Short bodies arrive whole

The openings of one ready lane share 3,000 characters (D96): each may take
the most that keeps them within that together when every body no longer than
it is whole, 1,000 at most and never less than 300. The session-start text
may take 6,000 characters.

*Measure:* seat `get_issue` before its first claim, 3 and 6 (X1), 5 (X5) → 0;
TALLY-10 still asked in round 1.

### N5. A notice says what was said, and an idle session is told it is idle

A group's newest notice of a comment carries the comment's first 200
characters (`comment` on the row, `said` in the desk's compact preview), and
every comment's row does in the row inbox (D97). For a desk that asks nothing
(no claim held, nothing queued, no move but the wait), the session-start hook
says so, lists the newest unread notice of each issue with what was said,
names the one `mark_notification_read` call that marks them read, and says
the session can end.

*Measure:* Athena calls by a session that does nothing else, 17 and 20 a run
(X1) → at most 6; seat `list_issue_comments`, 10 and 8 → at most 2.

## Acceptance: what moved

The harness, issues, hidden tests, briefs and models are the baseline's. Round
one is `b4d3af6` (X1 runs A6 and A7, X5 run AX3); round two is the tree with
N1 to N5 (X1 runs A8 to A11, X5 runs AX4 and AX5; A10, A11 and AX5 also have
the operator's `more_comments` and answered replies of N2 and the row inbox's
comments of N5, built after A8, A9 and AX4). The run report has every run's
row and the caveats.

**What an operator would see.** The same work lands. A seat now costs about
1.2 times what it costs in the folder, where it cost 1.5 times (X1; 1.3 to
1.2 in X5), and makes about 1.4 times the calls, where it made 2.1 times.
The operator costs what it did: about 1.8 times the folder's, on 3.5 times
the calls.

| X1, per run | Before (3 runs) | Round one (2) | Round two (4) | Folder (3) |
|---|---|---|---|---|
| Issues landed of 8 | 8, 8, 6 | 7, 8 | 7, 8, 7, 8 | 8, 8, 8 |
| Seat calls | 139, 145, 116 | 121, 121 | 101, 72, 89, 90 | 67, 60, 61 |
| of them to Athena | 79, 88, 65 | 71, 66 | 45, 38, 39, 34 | (the folder's files) |
| Seat turns | 145, 138, 104 | 127, 107 | 92, 64, 78, 79 | 73, 54, 55 |
| Seat cost, $ | 1.71, 1.69, 1.21 | 1.64, 1.33 | 1.38, 1.16, 1.11, 1.12 | 1.20, 0.88, 0.91 |
| Operator calls | 83, 78, 70 | 87, 75 | 73, 70, 76, 70 | 21, 22, 18 |
| Operator cost, $ | 2.04, 1.80, 1.55 | 2.00, 1.51 | 2.00, 1.59, 1.67, 1.65 | 1.05, 0.98, 0.92 |

| X5, per run | Before (2) | Round one (1) | Round two (2) | Folder (2) |
|---|---|---|---|---|
| Issues landed of 12 | 12, 12 | 12 | 10, 12 | 12, 12 |
| Seat calls | 172, 177 | 160 | 137, 145 | 93, 91 |
| of them to Athena | 89, 105 | 93 | 64, 72 | (the folder's files) |
| Seat turns | 165, 167 | 169 | 130, 137 | 92, 87 |
| Seat cost, $ | 2.07, 1.89 | 2.09 | 1.86, 1.79 | 1.53, 1.50 |
| Operator calls | 96, 97 | 119 | 94, 94 | 33, 28 |
| Operator cost, $ | 1.94, 2.04 | 2.15 | 2.09, 1.96 | 1.29, 1.34 |

**By requirement.**

| | Measure | Before | Round one | Round two | Target | |
|---|---|---|---|---|---|---|
| M1 | TALLY-10 asked in round 1, X1 | 1 of 3 | 2 of 2 | 4 of 4 | 4 of 5 | met |
| M1 | TALLY-10 landed by round 2, X5 | 0 of 2 | 1 of 1 | 2 of 2 | 2 of 2 | met |
| M2 | Seat `get_issue` + `list_issue_comments` per landed issue | 2.6, 2.9, 1.7 | 2.3, 1.9 | 0.4, 0.1, 0.6, 0.1 | 0.5 | met in 3 of 4, with N4 and N5 |
| M2 | Seat Athena calls per landed issue | 9.9, 11.0, 10.8 | 10.1, 8.3 | 6.4, 4.8, 5.6, 4.3 | 7 | met, round two |
| M3 | Claim and handoff ordering refusals, X1 | 0, 2, 0 | 2, 0 | 0, 0, 0, 0 | 0 | met, round two |
| M3 | The same, X5 | 2, 1 | 1 | 1, 0 | 0 | 1 left: a completion refused 409 |
| M4 | Seat `list_notifications` + `mark_notification_read` per landed issue | 1.0, 0.5, 0.3 | 0.9, 0.8 | 0.1, 0.3, 0.3, 0.1 | 0.1 | lower, not met |
| M5 | Seat desk, KB a read | 3.5, 3.9, 3.7 | 4.1, 4.5 | 5.1, 4.2, 5.6, 4.4 | 2.5 | not met: M1 and N4 put the queue's openings on it |
| M5 | Work-context bytes a seat read, KB a run | 72, 114, 72 | 36, 40 | 8, 19, 8, 17 | | fell: seats go on from the claim |
| M6, N2 | Operator `get_issue` + `list_issue_comments` a run | 27, 19, 22 | 35, 24 | 18, 20, 24, 9 | 10 | not met |
| M6, N2 | Operator calls a run | 83, 78, 70 | 87, 75 | 73, 70, 76, 70 | 50, then 60 | not met |
| M7 | Check-ins accepted past the ceiling, three-year ledger | 0 of 51 | 51 of 51 | | 51 of 51 | met |
| M8 | Dashboard, badge, attention card, one-year ledger, ms | 149, 42, 128 | 25, 11, 16 | | 40, 15, 30 | met |
| M10 | First hour, Haiku operator: turns; source or OpenAPI reads | 46; 5 | 30; 0 | | 30; 0 | met |
| N1 | Committing seat sessions shown the conventions | 23 of 24 | 2 of 4, 2 of 4, 1 of 5 | 28 of 28 | all | met |
| N1 | Commits under the default author, a run | 0, 0, 0, 0, 1 | 2, 3, 9 | 0 in all six | 0 | met |
| N3 | Seat work-context reads before a claim, X1 | 2, 7, 8 | 5, 5 | 2, 2, 2, 2 | 1 | lower, not met |
| N4 | Seat `get_issue` before its first claim, X1; X5 | 4, 2, 0; 3, 9 | 3, 6; 5 | 0, 0, 0, 1; 1, 2 | 0 | nearly |
| N5 | Athena calls by sessions that did nothing else, X1 | 23, 9, 8 | 17, 20 | 4, 4, 4, 2 | 6 | met |
| N5 | Seat `list_issue_comments`, X1 | 11, 10, 4 | 10, 8 | 2, 1, 1, 0 | 2 | met |

M9's cuts were built with their tests; the X3 legibility checks were not run
again in this pass.

**What did not move, and why.**

- *The operator.* `get_issue` fell (13 and 10 a run to 1 to 7) because a To
  check row carries the body. `list_issue_comments` did not: the operator, a
  model that starts each check-in with no memory, opens the threads of issues
  on which it answered a question or changed the scope, to compare the work
  with what it said, and at its final check-in it reads every issue's thread
  to be sure nothing arrived (10 to 14 calls). `more_comments` and the
  answered reply did not change that in three runs. Two candidates, neither
  built: the row carrying the thread's recent comments, the reader's own
  included, which the lane's 8,000 characters do not hold today; and one call
  that checks several finished issues. An operator in a browser sees the
  dashboard's To check panel and does neither; the pilot would say which
  matters.
- *The seat's desk* is larger than before the build, by the openings. It is
  read about once a session.
- *A claim's answer* is 2.6 to 3.3 KB, 11 to 14 times a run, and a claim made
  only to ask a question pays for the work it does not go on to do.

**An outcome to watch.** TALLY-3 (`delete`) was built as a marker line left in
the entries file, which its hidden test refuses, in 5 of 16 Athena runs (A5
before the build; A6, A8, A10 and AX4 after) and in none of 6 folder runs. The
operator's check passed it each time. That is not an established difference
(one-sided p about 0.17), and it is the same before and after the build. One
candidate cause: the issues built on TALLY-3 say "the rewrite of the entries
file that TALLY-3 introduces", and in the folder every agent reads every
issue, while an Athena seat sees an issue it blocks by title only. Not built:
showing the opening of each issue a claimed issue blocks would test it.

## Round three: the operator

After round two a seat cost about 1.2 times what it cost with the shared
folder, and the operator still cost about 1.8 times, on 3.5 times the calls.
Read call by call, the operator's transcripts in X1 runs A9 to A11 show where
its extra calls went; the folder operator reads one file per check-in and
makes 18 to 22 calls a run.

- **A second phone session that found nothing to do.** Two agents asked three
  questions within ten seconds of each other. The first push opened a short
  session that read the desk, which showed all three, and answered them; the
  other two pushes opened a second session, which read the desk and the
  threads to find them answered. Every run: 3 to 6 calls, $0.15 to $0.19.
- **Threads opened to read the operator's own words.** A To check row carried
  what the issue asked and what its completer said, not what the operator
  had answered, approved or changed on it, and the check is against those
  too ("the warning is exactly what I tell you"). 17 of the 57 thread reads
  in the three runs were of such issues.
- **A sweep at the last check-in.** The desk was empty, and in two of three
  runs the operator read every issue's thread and history (10 and 14 reads)
  to learn that each completion had been checked, which the to-check lane
  had already decided.
- **`list_approvals` in nearly every session** (4 to 6 a run), because the
  desk never named the approval queue. No approval was pending in any run.

### P1. A To check row carries what its checker said (D98, D99)

Each row carries `yours`, the reader's own newest three comments on the
issue, newest first; `more_comments` counts what the row does not show. The
lane's 8,000 characters are shared by need: a row that needs less than an
equal share leaves the rest to the rows that need more.

*Measure:* operator thread reads (`get_issue`, `list_issue_comments`,
`get_issue_history`, `get_issue_work_context`) a run.

### P2. The desk says what was checked (D100)

`work.checked`: completions from the last 7 days on issues the reader answers
for that one of them has answered, newest answer first, with who answered,
when, how, and a comment's opening words. The idle move says how many there
are.

*Measure:* thread reads at the last check-in.

### P3. The approval queue is on the operator's desk (D100)

An administrator's desk carries `asks.approvals`, the pending requests oldest
first, each with a `decide_approval` move, and its idle move says no
approval, question or finished work waits on them.

*Measure:* operator `list_approvals` calls a run.

### P4. A push waits for the one before it (D101)

A push waits two minutes after the one before it; a question answered in
the meantime is never pushed.

*Measure:* phone sessions a run, and the operator's cost.

### Acceptance, round three

The harness, issues, hidden tests, briefs and models are the baseline's.
Round two's tree (`main` at f9f6c77) ran A9 to A11 two days earlier and A12
and A13 the same day as the after-runs; round three's tree (97ddd13) ran A14
to A16. Two folder runs, F6 and F7, ran the same day as both.

| X1, per run | Round two (5) | Round three (3) | Folder (6) |
|---|---|---|---|
| Issues landed of 8 | 8, 7, 8, 7, 8 | 8, 8, 7 | 8 in each |
| Phone sessions | 2 in each | 1 in each | (no phone) |
| Pushes | 3 in each | 1, 2, 1 | |
| Operator calls | 70, 76, 70, 76, 71 | 64, 45, 54 | 18 to 23 |
| Operator thread reads | 21, 26, 10, 26, 16 | 14, 4, 7 | |
| Thread reads, last check-in | 10, 14, 1, 12, 4 | 5, 0, 1 | |
| `list_approvals` | 4, 4, 6, 4, 4 | 4, 4, 4 | |
| Operator cost, $ | 1.59, 1.67, 1.65, 2.09, 1.93 | 1.49, 1.22, 1.35 | 0.92 to 1.06 |
| of it phone sessions, $ | 0.36, 0.42, 0.42, 0.69, 0.72 | 0.20, 0.19, 0.22 | |
| of it check-ins, $ | 1.23, 1.25, 1.23, 1.40, 1.21 | 1.29, 1.03, 1.13 | 0.92 to 1.06 |

**What an operator would see.** The same work lands, the change of scope is
honoured in every run, and nothing is pushed before it is approved. The
operator costs about $1.35 a run where it cost about $1.79, and makes about
54 calls where it made 73: 1.3 times the folder's cost where it was 1.8
times, and 2.5 times its calls where it was 3.4 times. A12's and A13's first
phone sessions each wrote 53 to 55 thousand tokens to the prompt cache where
every other run's wrote 13 to 16 thousand, which added about $0.30 to each;
against A9 to A11 alone (about $1.64) the saving is about $0.29 a run, a
sixth of the operator's cost.

**By requirement.**

| | Measure | Round two | Round three | |
|---|---|---|---|---|
| P1 | Operator thread reads a run | 21, 26, 10, 26, 16 | 14, 4, 7 | moved |
| P2 | Thread reads at the last check-in | 10, 14, 1, 12, 4 | 5, 0, 1 | moved |
| P3 | Operator `list_approvals` a run | 4, 4, 6, 4, 4 | 4, 4, 4 | not moved |
| P4 | Phone sessions a run | 2, 2, 2, 2, 2 | 1, 1, 1 | moved |

**What did not move, and why.** *P3.* The operator calls `list_approvals`
straight after `my_desk` in every session, from habit, whatever its desk
says, including the idle move that says no approval waits. The lane stays
(a pending approval is now on the desk with its `decide_approval` move,
where it was only on the push and the approvals page), and the requirement
is reopened. *The check-ins* fell less than the phone did (about $0.11 a
run against $0.20): the operator still reads each finished change in git and
runs the tests, as its brief asks and as the folder's operator does.

**Caveats.** Three after-runs. The harness passes the push loop every 10
seconds; at the default of 60, questions asked together already share a pass
more often, so P4's saving here is larger than it would be in use. The rows
the after-runs read named the answer's fields flat (`answered_by`, `said`);
the built tree groups them as `answer`, with its author, as the ready lane's
`back_to_you` is. TALLY-3's marker line appeared once on each side (A12 and
A16), the outcome round two records as one to watch.

## Round four: what waits on the work

### P5. A work context shows what the issues it blocks ask (D102)

The one outcome where Athena did worse than the folder: `delete` (TALLY-3)
was built as a marker line left in the entries file, which its hidden test
refuses, in 7 of 21 Athena runs (A5, A6, A8, A10, A12, A16, AX4) and in
none of 8 folder runs (one-sided p about 0.07). The transcripts show no
reasoning about the choice; the failing seats wrote a tombstone row, the
passing ones and every folder agent kept the highest id in a file beside
the entries. What differs is what the builder read. TALLY-4 says "build it
on the rewrite of the entries file that TALLY-3 introduces"; a folder agent
reads it in the shared list of every issue, and an Athena seat claiming
TALLY-3 saw it under `dependencies.blocks` as the title "Edit an entry".
The operator's check passed the marker line every time.

Each issue in a work context's `dependencies.blocks` that is not done
carries the opening of its body, as a ready item does, in the full and
brief packets (the brief one is what a claim answers with).

*Measure:* runs in which TALLY-3 misses a hidden test, 7 of 21 Athena runs
→ fewer, over at least eight runs.

### Acceptance, round four

Eight X1 runs on the tree with P5 (A17 to A24, 2026-12-08), with the
harness, issues, hidden tests, briefs and models unchanged.

| X1 | Before P5 (21 Athena runs) | With P5 (8) | Folder (8) |
|---|---|---|---|
| TALLY-3 misses a hidden test | 7 (A5, A6, A8, A10, A12, A16, AX4) | 1 (A23) | 0 |
| The claim of TALLY-3 shows TALLY-4's opening | never | 8 of 8 | (every issue is in the list) |

**What moved.** One run in eight left a marker line, where one in three had.
That is the direction P5 was built for, and it is not established: the
one-sided p for 1 of 8 against 7 of 21 is about 0.26, and eight runs
cannot tell a rate of one in eight from one in three with confidence.
**What did not.** A23's seat was shown TALLY-4's opening, "build it on the
rewrite of the entries file that TALLY-3 introduces", and still wrote a
tombstone row; the operator's check passed it, as before. Seeing the later
issue is not the whole cause.

The rest held in all eight runs: the same work landed (all 8 issues passed
their hidden tests in seven runs; in A23 TALLY-3 was the one that did not),
the change of scope was honoured, final `master` was green and nothing was
pushed before Kevin approved it. A seat cost $1.13 to $1.58 a run (round
three: $1.27 to $1.39) and the operator $1.30 to $1.68 ($1.22 to $1.49).

**Not built.** Two candidates remain: more runs to establish the rate, and a
check that reads the issue's own words ("removes the entry with that id
from the entries file") against the file, which no part of Athena does.

