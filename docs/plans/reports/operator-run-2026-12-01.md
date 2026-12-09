# The operator specification's closing run: 2026-12-01

Code under test: `8eea2c5` (`main` after O6, #521), then the follow-ups below.
The specification is [`OPERATOR_SPEC.md`](../archive/OPERATOR_SPEC.md); its delivery
plan ends with "a short run with fresh agents: a seat with the hooks, and an
operator session supervising it".

## Design

- **The instance.** A fresh Athena, bootstrapped as the operations guide says,
  with every operator feature on: the push to a topic (`ATHENA_NOTIFY_URL`, a
  local stand-in for the operator's phone that kept every message), the
  metrics token, a trace URL template, and a registered forge source. Nothing
  unparked.
- **The forge.** A local stand-in watched the repository's `master`. On every
  push it reported two workflow runs to `/forge/gh`, signed as GitHub signs:
  `test` (the test suite) and `changelog` (a script that requires a changelog
  line for every issue key since 0.1.0), in progress and then their result.
- **The work.** "Tally", a small working codebase, and two issues the operator
  (Kevin) created and assigned to the seat (Sol): TALLY-1, a `report tag`
  command; TALLY-2, a CSV export whose format, the issue says, Kevin must be
  asked for ("do not guess"). The project's description links a conventions
  page (clone path, tests, commit format, a changelog line per issue).
- **The agents.** All fresh, on a mid-size model, each reaching Athena only
  through athena-mcp: Sol with the seat profile and `TRACEPARENT` in its
  environment, its host simulated as O2's check did (the real
  `athena-mcp hook session-start` output first in its context; the real
  `athena-mcp hook stop` run when it ended); Kevin's operator session with his
  administrator token and no profile set. The operator's brief listed what had
  reached the phone and Kevin's decisions (the bank's format; check completed
  work before closing it).
- **The measure.** Every call, every listing or schema read and every answer
  (first 6,000 characters) logged; each session's own report; the first two
  sessions interviewed.

## What happened

**Sol, first session (18 calls, 1 refused).** Read its desk, both issues and
the conventions page. Claimed TALLY-2 and asked the format with a
`needs_input` yield. Claimed TALLY-1, built it with tests, README and
changelog line, pushed, and completed it with `close_status: done`. Waited on
the answer (two waits, under a minute), re-claimed TALLY-2, built the export,
and completed it, also closing it. Its one refusal: completing before resuming
the question's handoff (409, "resume the open claim handoff"); it resumed and
completed at once. The stop hook let it end: it held nothing.

**The push.** The question reached the phone within seconds, once: "Athena: a
question for you", "Sol asks: What date format ..." with a link to the
questions. Nothing else was pushed; nothing else needed a person. A scrape of
`/metrics` with the metrics token read `open_questions 1`, `needs_you 1` and
the five parked subsystems; Sol's token was refused it (403), and the metrics
token read nothing else (401).

**CI.** Both pushes went green (`test` and `changelog`) and landed on their
issues.

**Kevin, first session (9 calls, none refused).** Answered the question with a
comment, from Kevin's notes. Then checked TALLY-1, which Sol had already set to
done: the issue, its history, its comments, and the clone, where he ran the
tests and the changelog script himself. He found a real defect CI does not
check (six compiled `__pycache__` files committed, no `.gitignore`),
reopened the issue and said exactly what to fix. Reported: "Athena gave me no
visible way to read the CI result", and that after his answer his desk still
listed Sol's question as asked of him.

**Sol, second session (6 calls, none refused).** Its session-start text said
only "claim_next_ready()"; its desk showed TALLY-1 back with Kevin's note. It
fixed it, pushed (CI green), and completed it, closing it again.

### What the first half showed

- **CI reached nobody.** Sol closed both issues itself, so neither reached the
  to-check lane of Kevin, who created them, and that lane is the one desk row
  that carried CI. Kevin checked through `get_issue`, the history and his
  clone; none of them carried it. In the work context `ci` came last: at
  character 9,626 of 10,044 of the lean packet, after the whole history, and
  the brief packet left it out. Sol read TALLY-2's packet brief.
- **Closing your own work skipped the check.** Sol: "Nothing told me to close
  the issues myself ... Nothing said Kevin wanted to review first." Kevin: he
  would have wanted "an 'awaiting your check' state instead of plain done; only
  a notification signalled it needed checking." That is habit E7.1 and D59 as
  built: a completion with `close_status` left nothing to check.
- **An answered question stayed asked.** After Kevin's comment his desk still
  listed it, with `comment_on_issue` as his next move, until Sol resumed.
- **Waiting for CI is not possible.** Sol would have waited for CI before
  closing; CI results are state, not events (D83), so `wait_for_events` cannot
  wake on one. With the follow-ups a seat reads CI on the issue or its packet.

## The follow-ups, built and checked

- **D85: closing your own work is not checking it.** A completion its
  completer closed stays on the to-check lane of whoever answers for it,
  marked `closed`, for 7 days, unless one of them comments that it is checked
  or reopens it. The completion answers with `to_check_by` and says so; the
  desk's move reads "another account completed and closed issue #2; its CI
  says success on 6472427d3d8c: check it, then comment that it is checked or
  reopen it with what is missing". The window bounds a lane that closing does
  not clear, and an upgrade's backlog.
- **D86: CI where a checker reads it.** The work context's `ci` follows
  `project`, before the protocol and the history; the brief packet and the
  issue read (`get_issue`, `GET /issues/{ref}`) carry its verdict (`state`,
  `commit`, `said_by`).
- **D87: an answered question is marked.** The desk's `asks.questions` marks
  a question another account has answered since it was asked (`answered`), and
  it is no longer a next move: it waits on its asker.

**Checked** on the same instance, restarted on the follow-ups, with a fresh
operator session and the same brief (nothing new on the phone). Its desk's
first two moves were the two closed completions, each naming what CI said. It
read both packets (`ci` at character 2,513 and 2,620, not 9,626), read the
diffs in its clone, ran the tests, accepted both and commented that each was
checked, which took them off the lane: 6 calls, none refused, "nothing
missing".

## Scorecard against the specification's "done when"

| | Done when | This run |
|---|---|---|
| O1 | an admin session with no profile lists `operator`'s tools | Kevin's session, admin token and no profile, listed the operator set; Sol's listed the seat's 29 |
| O2 | a fresh seat whose host applies the hooks settles a held claim before it ends | Sol ended holding nothing each time; the stop hook passed. (Held-claim blocking was checked before O2 merged.) |
| O3 | the tool log shows a session's calls by name | every MCP tool call is named in the request log (`tool=...`); no parked or retired tool was called |
| O4 | an approval reaches the topic once within one interval; `/metrics` scrapes with the metrics token | the question (not an approval: none arose) reached the topic once, within seconds; the scrape read the card's counts, and only the scrape token and an administrator read it |
| O5 | (trace on writes, a filter back) | every write of Sol's carried its session trace; `GET /events?trace_id=` returned them |
| O6 | a workflow run on an issue's branch shows on its work context and on the to-check row of whoever answers for it | met only after the follow-ups: before them the seat closed its work and CI reached no reader; after them both of the operator's checks read it |

## Interviews, in their words

- Sol, asked what would have helped most: "A clear 'ready for review' close
  path, which would say whether an agent may mark work done or should hand it
  to the operator. CI status shown on the issue would also have helped."
- Kevin, on the push: the line "was cut off mid-sentence, enough to know there
  was a question; I opened my_desk for full text."
- Kevin, on the listing: "far larger than needed (many fleet/admin tools)".

## Not done, recorded

- **Waiting on CI.** A seat that wants to complete only after CI passes reads
  the issue or its packet again; there is no wait for it (D83).
- **The operator listing.** 77 tools; the operator session used six of them.
  A narrower operator profile is a measure for a longer run.
- **The push line** is the queue row's reason, clipped; the full text is one
  `my_desk` away, which is where the operator went.
