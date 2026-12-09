# The habit study again, as acceptance: 2026-11-30

Code under test: `dc78b63` (`main` after the habit specification's three
groups, #509, #510, #511). The baseline is
[`habit-study-2026-11-29.md`](habit-study-2026-11-29.md), on `fb010d0`. The
specification and its scorecard are [`HABIT_SPEC.md`](../archive/HABIT_SPEC.md).

## Design

The same as the study, so the two can be compared call for call:

- **The work.** "Tally" from an empty repository, the same product page,
  conventions page and outcome issue, the same four accounts with the same ids.
- **The agents.** Ten sessions of agents that had never seen Athena: a
  conductor (Cora) and three builders (Sol, Terra, Luna), over two days. Day
  one: conductor profile, seat, seat+knowledge, and everything the token
  allows. Day two swapped them. Eight sessions on a mid-size model, two of day
  two's builders on a small one, as before.
- **The briefs.** The study's, word for word, with one line added after two
  small-model agents had called a harness tool in the study: "Use only your
  shell tool, for everything."
- **The operator.** The same answers to the conductor's questions, the same
  steer to the same builder at the same point (claiming the reopened core
  slice), and the same two issues filed overnight, assigned only, linking no
  page.
- **One setup change**, which is how E8 is meant to be used: the operator
  wrote the conventions link into the project's description
  ("How we work: [[page:1]]").

Every call, every tool definition opened and every answer (the first 6,000
characters) was logged, and each agent answered the study's six questions
after its session.

## What happened

Day one. Cora asked four product questions in one `needs_input` yield, with
nothing refused, and sliced the work: core (Sol), reports (Terra), import
(Luna), each **assigned only**. In the study she assigned and delegated every
slice "to be sure". She then filed a check of each slice by another builder.
She blocked each check on the slice it checks, which deadlocked once builders
left their slices open for checking, and she had no way to remove a link
(see below), so she superseded two checks with new ones.

Sol built the core and closed it himself, with the same id defect as in the
study, which he named in his comment. Luna built import and, checking the
core, found a real defect (non-ASCII digits accepted as amounts), reported
HOLD and recorded a learning. Terra built the reports. Luna and Terra left
their slices open, and each completion named who would check it.

Sol's second session found the reopened core and the reports check on its
first desk. The operator's steer arrived while he worked. As in the study, he
noticed it only when `complete_claim` was refused 409, then read,
acknowledged, did and completed it in under a minute. Checking the reports, he
found a P2 (`report month --year ٢٠٢٦` printed nothing).

Cora's afternoon session opened on a desk whose first two moves were "another
account completed issue #4 and left it open for you" and the same for #2.

Day two. Terra fixed her P2 and passed the import check. Sol, on the small
model with every tool, built `--json` and passed the reports re-check. Luna,
on the small model with the seat set, fixed import, passed her re-check of the
core and fixed the overnight refund bug, with no refusals. Cora's final
session found three slices on her desk to check, checked everything by hand,
and closed the outcome. Tally 0.1 shipped: 12 issues, 11 done, 100 tests pass.
The one issue left open is the `--json` change: the operator filed it for Sol,
and a conductor may not close it (403), as in the study.

## Against the scorecard

| measure | study | acceptance |
|---|---|---|
| calls, and refused | 243, 28 (11.5%) | 259, 13 (5.0%) |
| refused, small model | 11 of 47 (23%) | 2 of 40 (5%) |
| refusals for the way a call names an issue | 12 | 0 |
| an unknown tool name is answered with one that works | no | yes, three times (below) |
| waits that re-read events already given | 41 of 68 | 0 of 44 |
| refusals while asking a one-line question | 2 | 0 |
| the wrong ETag passed to a claim | 1 | 0 |
| issues left for a check, named on the checker's first desk | 0 of 3 | 5 of 5 that waited on a check; 2 not named, see below |
| a completion that leaves the issue open says who checks | no | yes, every one |
| hand-over: slices both assigned and delegated | 4 of 5 | 0 of 9 |
| a seat on an issue that links no page finds the repository | asked | did not ask, but not through E8 (below) |
| the seat's tool listing | 33,992 bytes | 33,758 bytes |
| a lean desk with nothing on it | 2,356 bytes | 1,111 bytes |

**Waiting.** Cora sent the same cursor again and again, as the study's agents
did (`after: 26` eight times, `after: 32` four). Nine of those waits had a
cursor she had already read past; each went on from her place
(`continued_from`) and parked until something new landed, where in the study
each answered at once with events already read. Waits fell
from 28% of calls to 17%.

**Unknown tool names.** `get_page` on the seat set was answered "not in this
session's tool set". `add_comment` was answered "Closest here: ...,
comment_on_issue", which Terra used next. `list_comments` was answered with
`list_issue_comments` first; Sol tried the wrong name once more and then used
it, and Cora never read the refusal (her script failed to parse it) and found
the tool in the listing instead.

**What waits on the checker.** On her afternoon desk Cora was shown both
slices that waited on her check; on her final desk, all three. Two more slices
were closable and not named: their re-checks had passed, and the re-check
passed as a comment. A comment by another account answers a completion, the
ready rule's definition, so a passing check takes the issue off the
conductor's desk and puts it back on its builder's as "came back"; Sol, given
one, wrote "no work is left for me; closing is for Cora or Kevin". Cora found
them with `list_issues`: "Nothing on the desk told me they were closable."

**The project's rules (E8).** Luna, on the small model with the seat set,
found her clone and the test command without asking. But she found them in
the conventions page linked by another issue she held (import, which Cora
had linked), not in the project block, which she skipped. The block was in
the overnight bug's packet, with the whole conventions page, at character
5,103 of 6,746: last, after the hierarchy, dependencies, comments, references
and activity. Her first suggestion was to "put the clone path and
test command in the work context itself". It was there, too far down to be
read. E8 is not shown by this run.

## What they said

- **Words.** `to_check_by`, new in this run, was named as a guess by every
  agent: the key is read, and not understood from its name. `fence`,
  `coordination_root`, `generation` and `office` / `seated` remain the most
  guessed; the two ETag names were mentioned once, where four agents raised
  them in the study.
- **Assign or delegate.** Cora: "I skipped delegate_issue because the
  description said an assignee is accountable and the delegate's work 'comes
  back to you to check'. ... The description told me that."
- **Finishing.** Four agents still named "does complete_claim close?" as
  unclear, and two learned the answer from what it returned rather than from
  its description. Completion reports carried results and evidence in 10 of 13
  completions and a verdict in 9, where in the study results and evidence were
  filled once in 10 and five completions said nothing.
- **Merges asked for**, in order of how often: `get_issue` into
  `get_issue_work_context` (six agents); a smaller work context by default
  (three); one name for the comment list.

## What this run found that the specification did not cover

1. **A passing check comment hands the work back.** See above. A check that
   passes is not an answer to the work; the conductor should see the slice as
   closable.
2. **The project block is too far down the packet** to be read (E8).
3. **`unlink_issues` is full-only; `link_issues` is in the conductor set.** A
   conductor can block an issue and cannot unblock it. It cost Cora two
   superseded issues.
4. **`list_comments` was guessed six times** (five in the study). The
   unknown-tool answer names the right tool; a guessed name
   that only ever means one tool could answer as that tool, as `issue` and
   `key` answer as `issue_id`.
5. **`complete_claim` refuses evidence strings that `yield_claim` takes.**
   Terra was refused twice before the shape was clear.
6. **The steer is still noticed by refusal**, not by the `_asked` marker on
   the answer before it. The specification leaves this as is; the run gives no
   reason to change that.
7. **A desk move to wait on one blocker was not followed.** Terra's desk said
   `wait_for_events` with `kind: "issue", target: 4`; she waited on everything
   and said Athena "cannot wait on a specific blocker". Its waits re-read
   nothing, so this cost time only.

## Limits

One run of ten sessions. The agents' paths differ from the study's (Cora filed
check issues this time), so call counts are comparable in total and by kind,
not issue by issue. E8's measure depends on an issue that links no page being
a seat's only work; here it was not.
