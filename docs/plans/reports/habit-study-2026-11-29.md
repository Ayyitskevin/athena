# What fresh agents do with Athena: a habit study, 2026-11-29

Code under study: `fb010d0` (`main` after the recovery specification, #508).
This report records what was observed. The changes it led to are in
[`HABIT_SPEC.md`](../archive/HABIT_SPEC.md).

## Why

Earlier runs asked whether Athena works: on a good day, then on a bad one.
This one asks what agents do with it when nobody tells them how. In those
earlier runs each agent saw 29 to 45 tools, so "none of the other tools was
ever called" was true by construction. Here some agents saw everything their
token allows, and every call and every tool definition they opened was logged.

## Design

- **The work.** "Tally", a command-line expense tracker, built from an empty
  repository: storage, a CLI with add, list and remove, two reports, CSV
  import, a README. One outcome for a conductor, with a product page, a
  conventions page, and the instruction to ask the operator where the product
  page decides nothing.
- **The agents.** Ten sessions of agents that had never seen Athena, each
  given only the MCP surface and one neutral brief: read the instructions, do
  what Athena says is yours. A conductor and three builders, over two days.
  Day two began with no memory, a bug the operator had found in what day one
  built, and a change request.
- **The variable.** The tool set. Day one: conductor profile (45 tools), seat
  (29), seat+knowledge (42), and everything the token allows (121). Day two
  swapped them. Day one ran on a mid-size model; two of day two's builders
  ran on a small one.
- **The operator.** Answered questions, steered one builder mid-task, filed
  the overnight issues.
- **Recorded.** Every call with its arguments and answer; every read of the
  instructions, the tool list, one tool's schema, or a resource. After each
  session, the same five or six questions, answered by the agent without
  tools.

## The sessions

| session | model | tool set | calls | refused | distinct names called | waits |
|---|---|---|---:|---:|---:|---:|
| conductor, day 1 morning | mid | conductor (45) | 60 | 2 | 14 | 48% |
| builder A, day 1 | mid | seat (29) | 7 | 1 | 5 | 0% |
| builder B, day 1 | mid | seat+knowledge (42) | 35 | 1 | 9 | 57% |
| builder C, day 1 | mid | everything (121) | 23 | 1 | 7 | 61% |
| builder A, day 1 later | mid | seat (29) | 19 | 3 | 10 | 0% |
| conductor, day 1 afternoon | mid | conductor (45) | 24 | 1 | 12 | 0% |
| builder B, day 2 | mid | seat+knowledge (42) | 7 | 1 | 6 | 0% |
| builder C, day 2 | small | seat (29) | 33 | 9 | 16 | 12% |
| builder A, day 2 | small | everything (121) | 14 | 2 | 9 | 7% |
| conductor, day 2 | mid | everything (121) | 21 | 7 | 10 | 0% |
| **all** | | | **243** | **28** | **26 real tools** | **28%** |

The work got done: eight issues, seven closed, 148 tests passing. The
conductor caught two real defects by running the code (ids reused after a
removal; README examples left stale by a later change), and the operator
found a third by hand (`add` refused a refund that `import` accepted).

## What they did

**Which tools.** 26 of 148. 226 of the 243 calls (93%) went to 20 tools of
the seat set. The three sessions that saw all 121 tools made 58 calls; one
was to a tool outside the working sets (`list_issues`) and two to a
conductor's tool (`get_project_brief`). They found tools by searching the
list for a word; two never read it whole. Never called from the seat set:
`begin_run`, `current_run`, `heartbeat_agent_run`, `claim_next_ready`,
`decline_delegation`, `decline_run_control`, `get_idempotency_key`,
`list_my_delegated_work`, `list_notifications`.

**Waiting.** 68 calls, 28% of all. 41 of them returned events the same
session had already been given: the agent sent its first cursor again. Three
of the four agents that waited did this, and three said so afterwards ("it
kept returning old events when I forgot to advance `after`"). Two wanted to
wait for one issue and did not find that `wait_for_events` can.

**Naming an issue.** 12 refusals were for the name of the argument that says
which issue: `issue` seven times, `key` three, `ref` twice on a tool that
takes only `issue_id`. 33 tools take a number; 2 take the key. Five more
refusals were for a tool name that does not exist (`list_comments` four
times) or is not in the session's set (`get_page`, on the seat set). These
counts are inflated: the study's command-line wrapper shows a tool's schema
only when asked, where an MCP host shows it always.

**Finishing.** Ten completions. Structured results and evidence were filled
once; `close_status` alone four times; nothing at all five times. No verdict,
findings, usage or candidate. On day one, four of five slices were closed by
their own author though the outcome asked for a check by someone else. On day
two, three were left open for a check, and nothing told the checker: the
conductor's desk said nothing was asked of it. It found them by listing the
project.

**Handing over.** The conductor set an assignee and also delegated, for four
slices: "I wasn't sure assigning alone would put an issue on a builder's
desk, so I did both ... I never learned which call caused it." Later it
assigned only, as the operator did; each was picked up.

**Asking.** The conductor asked four product questions in one yield, and was
answered in 77 seconds. A builder on the seat set had to ask where the
repository was: its issue linked no page, and the seat set cannot open one.
For that one-line question the yield was refused for missing evidence and
resume instructions, and the resume for a missing generation.

**Steering.** A steer sent mid-task was acted on in 40 seconds. Its marker
was on the builder's next answer, unread; the refusal of `complete_claim`
(`run_control_unanswered`) is what was read.

**Notes for a later session.** Notebook 0, learnings 0, runbooks 0, pages 0.
Everything was written as issue comments (22). The five sessions that started
with no memory found their place from the desk, the work context and those
comments; none looked for notes. "I wasn't sure who reads them."

**Reviews.** The review tools were looked at twice and not used: "they need
a review issue, a reviewer already assigned, and a submitted candidate." The
check was done by running the code and writing a comment.

**The ETag.** One 412: "the same name `_etag` appears in `get_issue` and as
the packet's own top-level key in the work context, which also holds
`issue_etag` ... I took the last `_etag` in the output."

**Housekeeping.** Marking notifications read and advancing the desk cursor
were 1% of calls. In the five earlier runs they were 14%: the idle move's
"wait here, or end the session" is being followed.

## What they said

Asked which words they had to guess at, of ten: `fence` and
`coordination_root` seven; `generation` seven; `office` and `seat` six; the
two ETag names four; that `complete_claim` does not close four; `candidate`
three.

Asked what to remove or merge first: one way to name an issue (five); fold
the desk's empty and repeated sections (five); merge `get_issue` and
`get_issue_work_context` (three); a wait that keeps its own place, or wakes
for one issue (three); what waits for my check on my desk (two); assign and
delegate (one).

## What the size of the tool set did

Nothing that could be measured. The builder with 121 tools used seven. The
one cost of a small set was the seat that could not open a page. The small
model was refused 11 times in 47 calls (23%), the mid-size one 17 in 196
(9%), nearly all of it names.

## Limits

Ten sessions, one small project, about fifteen minutes of work each: the
counts show direction, not rates. Agents drove the tools through a
command-line wrapper, which hides schemas until asked and lets an agent run
several calls in one command without reading each answer. Interview answers
are the agents' own account; one attributed a guess to a guide that does not
contain it.
