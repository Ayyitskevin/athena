# Athena, on a bad day: what broke is told to the one it broke for

Date: 2026-11-29. Baseline: `fdf75ea` (`main` after the conversation
specification and its follow-up, #504).
Status: **specified. Proposed to the owner on 2026-11-29 as the next step and
written under his standing delegation ("default to your recs"). Every decision
below is reversible. Built: R1, R3, R5 (#505); R2 (#506); R4 (#507); the
acceptance run and R2.4, which it found (#508). Complete.**
Requirement IDs begin `R`. Decision IDs continue the conversation
specification's, from D47.

## Why this specification

The conversation specification was tested twice, both times on a day when
everything worked. Its acceptance run was interrupted by accident (the host
stopped for two and a half hours), and the two worst things it left came from
that interruption: a seat that cleared its own lapsed lease and was offered
nothing, and a steer the seat had acknowledged and could no longer answer.

So this run broke things on purpose. A fresh instance, an operator in a
browser, and five sessions of agents that had never seen Athena:

1. two seats were killed 45 seconds into a claim, with work uncommitted;
2. one of the two leases was then lapsed, as if the host had stayed down;
3. a third seat was steered, and the server was stopped for three minutes
   before she could read it (the steer's lifetime was set to two minutes for
   the run; the default is an hour);
4. her slice shared a file with a dead seat's slice;
5. she asked the operator a question, and the operator did not answer for
   ten minutes, then answered after every session had ended;
6. two new sessions, with no memory, were started for the two dead seats.

Recovery mostly worked. Both dead sessions were flagged to the operator
within two minutes. Both replacement sessions finished their slices with no
refusal. The outage lost no write. What did not work has one shape: something
broke, and the one it broke for was not told.

## Principles

1. **A thing that fails is told to its sender.** An instruction that was never
   read, a call that never arrived: the one who sent it learns that, in the
   place it already looks.
2. **What you hold is the first thing your desk says.** A session that starts
   with no memory reads the desk and nothing else.
3. **Waiting has an age.** A time something was asked is a fact; how long it
   has waited is what the reader needs.
4. **No new route, tool or table.** Sentences, one refusal code, and rows on
   surfaces that already exist.

## Measured on the baseline

| measure | value |
|---|---|
| a dead session, flagged to the operator | within 2 minutes ("missed its check-in") |
| a lapsed lease, shown to the operator | at once ("the lease expired", "Expired leases 1") |
| replacement sessions that finished with no refusal | 2 of 2 |
| writes lost or doubled by a three-minute outage | 0 |
| a new session that holds a live claim: its desk's first move | "nothing is asked of you and nothing is ready": wait |
| a steer that expired unread: the agent | never told; found by luck 14 minutes later, on a last `list_run_controls` |
| the same steer: the operator | not on the attention card; a count in a table ("1 expired unanswered") |
| answering a control that has expired | refused, also when it was acknowledged in time (the acceptance run) |
| what a call answers while the server is down | `[Errno 111] Connection refused`, `tool_failed` |
| calls refused during the three minutes | 14, one every ten seconds |
| operator rows that say how long something has waited | 0 of 3 kinds (question, missed check-in, answered question) |
| a question asked again, still unanswered | its time reset, 03:54:47 to 04:07:09 |
| sessions that had to guess their first event cursor | 2 of 2 that reported on it (and one in the run before) |
| two claims on one file | neither declared it; git caught it; merged by hand |

## Requirements

### R1. What you hold is on your desk

The replacement session for the first dead seat opened its desk. It held a
live lease on an unfinished issue, claimed by the session that died. `next`
said "nothing is asked of you and nothing is ready" and named
`wait_for_events`. The session ignored that and went on with the claim. One
that had done what `next` says would have waited on its own claim until the
lease ran out.

**R1.1 A claim you hold is a move.** For each active lease the reader holds
that is not within its renewal window, `next` carries: "you hold issue #N:
read it and go on, or put it down with yield_claim or complete_claim", naming
`get_issue_work_context`. It comes after everything asked of the reader and
before ready work. While a reader holds a claim, the desk never says nothing
is asked of it.

**R1.2 The idle move says where to start reading, and that a session may
end.** `wait_for_events` in the idle move carries `after`: the reader's cursor,
or 0 when it has none. Its sentence says the desk keeps what arrives, so a
session with nothing to do may end. Two sessions guessed `after: 0`, and two
waited 70 and 200 seconds after finishing because nothing said they could
stop.

*Done when* the acceptance run's replacement session, holding a live claim,
is sent to it by its first desk read, and no session reports guessing a
cursor.

### R2. An instruction that was not read is not lost quietly

The operator steered a working seat. The server went down; the steer's
lifetime ended while it was down. Afterwards it was on no desk, rode on no
answer, and made no notification; its event is not in the addressed agent's
feed. The operator's attention card said nothing. The seat found it fourteen
minutes later by listing every control as a last check before stopping, did
what it asked, and was refused when it tried to say so.

**R2.1 The sender is told.** A control that expired unacknowledged is on the
operator's attention card and Now queue, in words: the kind, whose run, when
it was sent, when it expired, and that it was not read. Its link is the run's
control form. It stays while it is the newest control of its kind for that
run and expired within the card's window, so sending the instruction again
clears it.

**R2.2 A control acknowledged in time can still be answered.** Expiry ends
the wait for a receipt. An agent that acknowledged a control before it
expired may complete or decline it afterwards, and the settlement is recorded
as any other. In the acceptance run a seat acknowledged a steer in seven
seconds, did the work, and was refused two and a half hours later.

**R2.3 A control that expired unread stays unread.** It is not delivered late:
an instruction past the lifetime its sender gave it is the sender's to send
again (R2.1). The refusal of an attempt to answer it says so, and that the
operator has been told.

**R2.4 A wait says when something is asked of its waiter.** Added by the
acceptance run. A `wait_for_events` that is parked when a control arrives for
its run ends at once, and any wait with a control unread answers
`wait.outcome: "asked"` where it read `"timeout"`. A control that was already
waiting when the request arrived does not shorten the wait, so a caller that
keeps waiting without reading it is parked as it asked. A batch that landed is
still `event`. `acknowledge_run_control` says what R2.2 decided: a control
acknowledged in time can be answered after it expires.

*Done when* in the acceptance run the operator's card shows the expired steer
without the operator looking for it, a steer sent again is read on the seat's
next answer, and an acknowledged control is completed after its expiry.

### R3. A server that cannot be reached says so

Every call during the outage answered
`{"detail": "[Errno 111] Connection refused", "code": "tool_failed"}`.
The MCP server has a refusal for this, `athena_no_response`, and never gives
it for a real connection failure: it walks to the bottom of the exception's
chain, finds the operating system's error under the network library's, and
reports that. The test for it raises the network error with nothing under it.

**R3.1 The failure is recognised wherever it sits in the chain.**

**R3.2 Not reaching Athena is told apart from not hearing back.** A
connection that was never made answers `athena_unreachable`: Athena could not
be reached, nothing was sent so nothing was applied, the caller's lease and
local work are as they were, and when to try again (`retry_after_seconds`).
A request that was sent and got no answer keeps `athena_no_response`: whether
a write applied is unknown, read the target before retrying.

*Done when* a test refuses a real connection and gets `athena_unreachable`,
and the acceptance run's seat makes no more than half the refused calls
(7 of 14) in the same three minutes.

### R4. Waiting has an age

The operator's row for the unanswered question read the same, word for word,
at 0, 6 and 10 minutes: its time asked, and nothing on how long that was.
Then the seat resumed its own unanswered question to act on the steer and
asked it again, and the row's time moved forward twelve minutes.

**R4.1 Rows that wait say for how long.** The Now queue's rows and the
questions panel give the age beside the time ("asked 03:54:47 UTC, 12m ago"),
as the expired-lease row already does.

**R4.2 A question asked again keeps its first time.** While no other account
has answered, the time shown for a question is that of the first
`needs_input` yield of its asker on that issue since the last answer. The
later yield is still the handoff that is resumed.

**R4.3 A missed check-in says when the last one was.** "Held by Sol: no
check-in since 03:46:24 UTC (2m 40s ago); its session has probably ended. The
lease runs until 04:16:17 UTC." The row's link to the issue is named for what
the operator does there: release the lease.

**R4.4 An answered question says whether anyone is there to read it.** "answered,
waiting on the agent" is followed by the asker's last check-in and its age.
In the run the answer was given after every session had ended, and the row
said "Nothing to do until the agent resumes".

*Done when* each of the three rows carries an age in the acceptance run, and
the question that is asked again keeps its first time.

### R5. A description points only at what its reader can open

Four sessions across two runs said the same thing: tool descriptions name
`docs/CLOSEOUT_RECIPE.md`, `docs/ACTIVE_WORK.md`, `docs/CONDUCTOR_RECIPE.md`
and `docs/ATOMIC_PICKUP_SPEC.md`, and the server offers four resources, none
of them these. The follow-up to the conversation specification read this once
and left it, because no call had been spent on it. It has now been raised in
every session that reported on documents.

**R5.1** A tool description names a document only by a resource the server
serves. The six pointers by repository path are removed; where the loop guide
(`athena://docs/loop-guide`) covers the rule, the description names that.

**R5.2** `wait_for_events` says that `wait` is in its answer only when it
waited (`wait` above 0). Its description promised the key always.

*Done when* no description names a path the server does not serve, held by a
test.

## Considered and not done

- **Delivering an expired control late.** The lifetime is the sender's
  statement of how long the instruction is good for. R2.1 gives the decision
  back to the sender.
- **Asking without giving up the claim.** "Asking releases the lease. I could
  not ask and keep working." The seat did the decided work first and asked
  last, which is the right order. A question that holds a lease is a lease
  nobody is working under.
- **Making seats declare the files they touch.** One seat said it declared
  nothing because it expected a refusal; pickup from the desk declares
  nothing by default. Two slices met in one file, git said so, and the merge
  took a minute. The fence would have refused work that was, in fact, fine.
  This needs evidence from real use before anything is changed.
- **A note of where a dead session's work stood.** Both replacements had to
  judge half-written code they did not remember writing, and both did it
  well: read it against the issue, test it, keep it. Athena cannot see an
  uncommitted file, and a required progress note is a cost on every claim to
  help the rare one.
- **A check-in proves a process, not a model.** Two finished sessions kept
  checking in for five minutes because their MCP processes were still up.
  They held no claim, so nothing was flagged. The pages already say a
  check-in is not proof of work.
- **The generated branch name.** `office.chair.checkout_hint` said
  `athena/shop-2` where the operator's page said to push to master. Both
  sessions followed the page, as they should.
- **Naming the run to continue.** Both replacements continued the dead run
  with `begin_run`, as the boot block says.

## Compatibility

- R1.1 adds a desk `next` move for a held claim. A reader that holds one is
  no longer told nothing is asked of it.
- R1.2 adds `after` to the idle move's arguments and words to its sentence.
- R2.1 adds a row kind to the attention ranking and a count to the card.
- R2.2 accepts a settlement that was refused: complete or decline of a
  control acknowledged before its expiry.
- R2.4 adds `asked` to the outcomes of a wait, and ends a parked wait early
  when a control arrives for its run.
- R3 adds the MCP refusal code `athena_unreachable` with
  `retry_after_seconds`, and gives `athena_no_response` where `tool_failed`
  was given for a connection failure.
- R4 changes words on operator pages, and the time a re-asked question shows.
- R5 removes six pointers from tool descriptions.

Not changed: routes, tools, tables, migrations, visibility (hidden reads as
missing), what expiry means for a control nobody acknowledged, coverage
floors.

## Decisions

Proposed under delegation, each reversible:

- **D47.** A claim you hold is on your desk's `next`. To reverse: remove the
  move; the lease lane still lists it.
- **D48.** A control that expired unread is the sender's to know about and to
  send again. It is not delivered late.
- **D49.** Expiry ends the wait for a receipt. A control acknowledged in time
  can be settled after it. To reverse: restore the refusal.
- **D50.** Unreachable and unanswered are two refusals, because only one of
  them knows that nothing was applied.
- **D51.** A question asked again unanswered keeps its first time.
- **D52.** Tool descriptions name resources, never repository paths.
- **D53.** A wait is ended by a control for its own run, and names it in its
  outcome. To reverse: drop the outcome; the marker still rides on the answer.

## Delivery

One pull request per group, merged when hosted CI is green and the local
product gate passes on its head:

1. this specification with R1, R3 and R5 (what an agent reads);
2. R2 (controls: the sender is told, and a receipt keeps its right to answer);
3. R4 (the operator's rows).

Then the same bad day again, with fresh agents, as the acceptance test: the
fourth pull request carries its results and R2.4.

## Acceptance run

2026-11-29, on a fresh instance running the code of all three groups, with
the baseline's slices, operator and faults: two seats killed 45 seconds after
they claimed, one of their leases moved into the past, the server stopped for
three minutes under a third seat with a steer outstanding (controls live 120
seconds on this instance), new sessions with no memory for the two dead ones,
a question left unanswered for ten minutes, and an answer given after every
session had ended. Five sessions of agents that had never seen Athena made
114 calls. Three were refused, all during the outage.

What happened, by requirement:

- **R1.1.** The replacement for the seat whose lease was still live opened
  its desk on "you hold issue #2: read it and go on, or put it down with
  yield_claim or complete_claim". It found uncommitted code in its clone,
  checked it against the issue, kept it, rebased over two other slices and
  closed. The other replacement, whose lease had lapsed, was led back to its
  issue, found the work pushed and never reported, verified it and closed.
  Neither was refused anything (28 and 22 calls; 29 and 24 on the baseline).
- **R1.2.** No session guessed its first cursor: all four that read events
  began with no `after`. Both replacements, once finished, waited under two
  minutes and ended, as the idle move says they may.
- **R3.** The seat under the outage was refused three times in 183 seconds
  (14 on the baseline): one comment, repeated under one key about every 35
  seconds, each answered `athena_unreachable`, "nothing was sent, so nothing
  was applied ... Make the same call again in 30 seconds; local work can go on
  meanwhile". It committed and pushed while the server was down, and its
  fourth attempt landed nine seconds after the server came back. Nothing was
  lost or written twice.
- **R2.1.** The steer expired with the server down. When it came back the
  attention card read "Run controls that expired unread", and the Now queue
  "A steer to Luna was not read: it expired at 15:46:15 UTC; sent 15:44:15
  UTC. Send it again if it still applies", with nobody looking for it. The
  operator sent it again; the row cleared; the seat was told on its next
  answer, acknowledged it nine seconds after it was sent and completed it a
  minute later. Its line is in the repository.
- **R4.1, R4.3.** At the first look, two minutes after the kills: "Held by
  Terra: no check-in since 15:39:53 UTC (2m ago); its session may have ended.
  The lease runs until 16:09:28 UTC; release it on the issue page to free the
  issue now". The unanswered question's rows read "(1m ago)", "(6m ago)" and
  "(10m ago)" at the three looks.
- **R4.4.** The operator answered three minutes after the last session had
  ended: "answered, waiting on the agent (Luna last checked in 16:06:04 UTC
  (3m ago))".
- **R5.** No session spent a call on a document it could not open.

Two measures did not come up on their own, and were driven by hand over the
seat's own MCP session after its agent had ended, on the same instance:

- **R2.2.** A steer acknowledged with 115 seconds left was completed ten
  seconds after it expired, and accepted.
- **R4.2.** The session resumed its own unanswered question and asked it
  again at 16:04:21. The rows still read "asked 15:48:35 UTC (18m ago)".

What it found, and what was done:

- **Fixed in this change (R2.4).** To bring about the second asking, the
  operator steered the seat while it waited on its question. The seat was
  waiting in a loop of 25-second waits that printed each wait's outcome and
  opened an answer only when it held events. Five answers in a row said
  `outcome: "timeout"` with the steer marked beside it; the seat read
  "timeout" five times, and the steer expired unread. The operator's card
  said so two minutes later (R2.1), which is how it was found. A parked wait
  is now ended by a control for its run, and a wait with one unread says
  `asked`. The same seat hurried its first steer because
  `acknowledge_run_control` said "refused once it is settled or expired" and
  nothing said an acknowledged control can still be answered; it says so now.
  Checked by hand on the same instance, restarted on this change: a
  25-second wait ended 0.03 seconds after the steer was sent, with
  `outcome: "asked"`; the next wait, the steer still unread, parked its full
  five seconds and said `asked`; once it was acknowledged a wait said
  `timeout` again.
- **Read again and left as they are, each with its reason:**
  - Both replacements continued the dead session's run with `begin_run` from
    `identity.last_run`, and both called it a judgement. Four sessions of
    four, over two runs, chose it; a move for it would be on every first desk
    to save a decision nobody has got wrong.
  - One replacement could not tell whose the uncommitted code in its clone
    was: no comment, no handoff, no declared paths. It tested it against the
    issue instead of trusting it. This is "a note of where a dead session's
    work stood", above, and the reason there holds.
  - A replacement read a notification of its own lapsed lease after it had
    re-claimed and closed the issue. Its own first wait had recorded the
    lapse, as the feed does on entry. The record is true: the lease did
    lapse, and it read the notification as history.
  - `renewals_without_progress: 1` on a renewal made just after a comment
    made two seats look twice. The count is renewals since the holder's last
    recorded work, this one included; neither acted on it and nothing is
    raised before three.
  - Two claims met in one file again. One had declared it, the other (made
    by the session that died) had declared nothing; git said so at the
    rebase, and the replacement kept both sides. "Making seats declare the
    files they touch", above, stands.

## Scorecard

| measure | baseline | target | now |
|---|---|---|---|
| a new session holding a live claim: its desk's first move | wait | the claim | the claim |
| a steer that expires unread: the operator is told | no | on the attention card | on the card and the Now queue, twice |
| completing a control acknowledged before it expired | refused | accepted | accepted, ten seconds after expiry (by hand) |
| what a call answers while the server is down | `[Errno 111]`, `tool_failed` | unreachable, nothing applied, when to retry | `athena_unreachable`, nothing applied, again in 30 seconds |
| calls refused during a three-minute outage | 14 | 7 or fewer | 3 |
| operator rows that say how long something has waited | 0 of 3 kinds | 3 of 3 | 3 of 3 |
| a question asked again unanswered keeps its first time | no | yes | yes (by hand) |
| sessions that guessed their first cursor | 2 of 2 | 0 | 0 of 4 |
| replacement sessions that finished with no refusal | 2 of 2 | 2 of 2 | 2 of 2 |
| a dead session, flagged to the operator | within 2 minutes | within 2 minutes | at the first look, 2 minutes after the kill |
| a steer sent to a seat that is waiting: read before it expires | not measured | | no (5 waits said "timeout"); with R2.4 the wait ends in 0.03 s and says "asked" (by hand) |
