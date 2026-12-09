# Athena, by habit: a tool takes what the agent is already holding

Date: 2026-11-29. Baseline: `fb010d0` (`main` after the recovery
specification, #508).
Status: **specified. Accepted by the owner on 2026-11-29 ("lets go with your
rec"). Every decision below is reversible. Built: E1, E2, E3 and E7.2
(#509); E4 and E5 (#510); E6.2, E7.1 and E8 (#511). E6.1 was revised: see
D60. Accepted on 2026-11-30 by the same study run again (see Acceptance):
eight measures met, one met for every issue that waited on a check, one not
exercised, and E8 not shown. The five follow-ups that run found, E9 to E13,
are specified and built in one pull request (see Follow-ups).**
Requirement IDs begin `E`. Decision IDs continue the recovery
specification's, from D54.

## Why this specification

The last three specifications asked whether Athena works: for one agent's
day, for a conversation with the operator, on a day when things break. This
one comes from watching what agents do when nobody tells them how.

Ten sessions of agents that had never seen Athena built a small program from
an empty repository, over two days, with three different tool sets and two
sizes of model. Every call was logged, and every agent was asked the same
questions afterwards. The record is
[`reports/habit-study-2026-11-29.md`](../reports/habit-study-2026-11-29.md).

The work got done, and the conductor caught two real defects by running the
code. What the study found is not a failure. It is a cost, paid a little on
every call:

- an agent holds `TALLY-6`, and 33 of 35 tools want a number;
- 41 of 68 waits read events the agent had already been given;
- a one-line question needs four texts and a token the agent must fetch;
- work left open for a check is on nobody's desk;
- the same hand-over is done with two verbs, "to be sure";
- a seat whose issue links no page cannot learn where the repository is.

Each is small. Together they are most of the refusals and a quarter of the
calls.

## Principles

1. **A tool takes what the agent is already holding.** The key it was shown,
   the question it wants to ask, the lease it holds. Nothing it must fetch
   first only to hand back.
2. **One way to do what agents do every day.** Name an issue, hand it over,
   finish it. Where two ways exist, both end in the same place.
3. **What waits for you is on your desk.** Including work someone finished
   and left for you to check.
4. **Nothing an agent uses today stops working.** A name that leaves a
   listing still answers.
5. **The listing gets smaller.** The seat's tool listing ends below the
   33,992 bytes it starts at.
6. **No new route, tool or table.**

## Measured on the baseline

| measure | value |
|---|---|
| calls, and refused | 243, 28 |
| refusals for the name of the argument that says which issue | 12 |
| refusals for a tool name that does not exist or is not in the set | 5 |
| tools that take an issue's key, of those that take an issue | 2 of 35 |
| waits, and those that re-read events already given | 68, 41 |
| refusals while asking a one-line question | 2 (missing evidence and resume instructions; missing generation) |
| lease reads, and those made only because a claim was next | 5, 3 |
| the wrong ETag passed to a claim | 1 (the packet's `_etag` for the issue's) |
| issues left open for a check, named on the checker's desk | 0 of 3 |
| slices handed over with two verbs where one would do | 4 of 5 |
| a seat whose issue links no page | asked the operator where the repository is |
| completions that say who checks the work now | 0 of 10 |
| the seat's tool listing | 33,992 bytes |
| a lean desk with nothing on it | 2,356 bytes |
| the same for a new seat in the test suite | 1,558 bytes |

## Requirements

### E1. One way to name an issue

Agents are shown keys. A desk row, a work context, a comment and the
operator's own words all say `TALLY-6`. `get_issue` and
`get_issue_work_context` take that; the other 33 tools take only the number.
Seven agents called the argument `issue`, three `key`, and two passed `ref`
to a tool that has no such argument, because two tools do.

**E1.1 `issue_id` takes the number or the key**, on every tool that has it.
A key is resolved as the caller: an issue the caller cannot see reads as
missing, as it does everywhere.

**E1.2 An issue named `issue`, `key` or `ref` is taken as `issue_id`**, on a
tool that has `issue_id` and no argument of that name, when `issue_id` is not
given. The listing shows `issue_id` only. `ref` on the two reads becomes one
of these: it still answers and is no longer listed.

**E1.3 An unknown tool name answers with what was probably meant.** The
refusal names the closest tools this session has, or says that the tool
exists and is not in this session's profile.

*Done when* no call in the acceptance run is refused for the way it names an
issue, and a refusal for an unknown tool names a tool that would have worked.

### E2. A question takes a question

"For a one-line question it felt heavy." Asking is a yield, and a yield
carries what a hand-back needs: attempted work, evidence, resume
instructions. Then the answer is read by claiming again and resuming with a
generation.

**E2.1 A `needs_input` yield needs only its question.** Attempted work and
resume instructions are optional for that reason. Handing work back still
requires what was attempted and how to resume. Evidence is optional for
both: a hand-back with nothing to show says so in its attempted work.

**E2.2 The holder's generation is optional** on `yield_claim`,
`resume_claim_handoff` and `complete_claim`. Left out, it is the lease the
caller holds on that issue. A caller that holds none is refused as today.
The refusal for a missing generation already named it, so the argument
protected nothing; it cost a call.

**E2.3 `resume_claim_handoff` with no token resumes the issue's open
handoff.**

**E2.4 A claim is not preceded by a lease read.** The work context of an
issue its reader may claim says `claim_issue with issue_etag`, where it sent
the reader to `get_issue_lease` first. A claim that someone else holds is
refused with the holder, as it always was, so the read told the claimant
nothing the claim would not.

*Done when* an agent in the acceptance run asks and reads the answer with no
refusal.

### E3. One name for an ETag

The work context answers with `issue_etag`, the issue's tag, and `_etag`, the
packet's own. `get_issue` answers with `_etag`, the issue's. A conductor took
the last `_etag` it saw and was refused 412.

**E3.1 In an MCP answer, `_etag` beside an issue is the issue's.** No tool
takes the work context's own tag, so the lean packet leaves it out. The
explained packet carries it as `work_context_etag`, the name
`claim_next_ready` already gives it.

**E3.2 The server instructions say it in one sentence.**

### E4. A wait remembers where you are

Three of four agents that waited sent their first cursor again and again.
Each wait answered at once with events they had read.

**E4.1 `wait_for_events` goes on from this session's last answer** to the
same read (a read is its filters). With no `after` it continues from there;
the first such call of a session starts where it does today. A wait (`wait`
above 0) whose `after` is behind that place goes on from the place too, and
says so (`continued_from`). `after` with `wait=0` is answered from there, as
today.

The second sentence was not in the first draft. Every one of the 41 stale
waits gave an `after`: agents copied the cursor from the desk's move and sent
it again. A rule for a missing `after` alone would have changed none of them.
A wait asks to be woken by something new, so it is never answered with only
what the session was given.

**E4.2 A read that repeats says so:** asked for again on purpose (`after`
with `wait=0`), the answer's `repeated` counts the events this session
already had.

**E4.3 An issue that waits on another is on the desk, with the wait.** An
assigned issue with an open blocker was on no lane at all: its seat read
"nothing is asked of you and nothing is ready". `work.blocked` lists the
reader's own issues that only a blocker keeps from being ready, with the
blockers the reader may see and a count of those it may not. When nothing
else is asked, the desk's move is the wait for the first one's blocker
(`kind: "issue"`, `target`), where two agents polled the whole feed and read
verbs.

*Done when* five or fewer waits in the acceptance run return events the
session was already given.

### E5. What waits for your check is on your desk

Three issues were finished and left open for the conductor. Its desk said
"nothing is asked of you". It found them because it distrusted the desk.

**E5.1 Work completed and left open is on the desk of whoever answers for
it** (`work.to_check`): the issue's assignee or creator, the account that
delegated it to whoever completed it, or the assignee or creator of its
parent. It is there while the issue's newest settlement is another account's
completed claim that nobody else has answered and nobody holds the issue. The
row names who finished and when; the move is to read it and close it or say
what is missing. An answer is the ready rule's own: a comment, a status or
assignment change, or a claim, by an account other than the completer. So
what takes the issue off the checker's desk is exactly what offers it back
to its completer.

**E5.2 A completion that leaves the issue open says who it waits on now**
(`to_check_by`, the accounts whose desk names it), or that nobody else
answers for it and what closes it.

**E5.3 A ready row says when it came back** (`back_to_you`): an issue the
reader completed and another account answered since is marked so, with who,
when and how.

**E5.4 The lean desk leaves out a lane that is empty**, as it already leaves
out a key that is null.

*Done when* every issue left for a check in the acceptance run is named on
its checker's first desk.

### E6. One hand-over

"I took the assignee to be the accountable owner, and a delegate to be a
contributor who does the work. I wasn't sure assigning alone would put an
issue on a builder's desk, so I did both."

**E6.1 Either verb, alone, puts the issue with someone who answers for
it.** Delegating already put the issue on the delegate's desk (its
delegations and ready lanes), and with E5.1 what the delegate finishes goes
to the delegator's desk to check. So delegation does not also assign.

As first written, E6.1 had delegating an unassigned issue make the delegate
its assignee. Built, it broke four tests that each said something true: a
delegate that declines, or that the operator removes, would have stayed the
assignee, so the issue would keep landing on its desk and re-routing it
would need a second act. See D60.

**E6.2 The two descriptions say when each is for.** Assign gives an issue to
the account that answers for it. Delegate adds an agent to work an issue: it
is then on that agent's desk, no assign needed, and what it finishes comes
back to the delegator to check.

### E7. One finish

Five completions of ten said nothing. Four agents had to read twice that
`complete_claim` does not close.

**E7.1 `complete_claim`'s description leads with its two endings:** with
`close_status` the issue is closed; without, it stays open and goes to
whoever answers for it (E5.1).

**E7.2 The shape of an evidence item is listed once.** It was written out
in full in two schemas, 690 bytes of the seat's listing for the second.
`complete_claim` keeps the typed shape. `yield_claim` lists an item as a
string or an object and says the object is `complete_claim`'s. What either
accepts is unchanged. (Built with group 1: it is what pays for E1's wider
`issue_id` in the listing.)

### E8. A project's rules travel with its work

The operator filed a bug and linked the outcome, not the conventions page.
The builder on the seat set could not open a page, searched the disk for the
repository, and asked.

**E8.1 A work context carries its project's description, and the pages that
description links arrive inline**, as the issue's own links do. An operator
writes "how we work here" once, on the project. The full packet carries it as
`project` (an excerpt of up to 4,000 characters, and up to three pages the
reader may see, by `[[page:N]]` or `[[Title]]`, that the issue does not already
link); a project with no description adds nothing, and the brief packet does
not carry it.

*Done when* a seat in the acceptance run, on an issue that links no page,
finds the repository without asking.

## Considered and not done

- **Removing `get_issue` or `delegate_issue` from the listings.** A literal
  merge would break every prompt written against them. E1, E3 and E6 make
  the pairs behave as one. Which names leave the listing belongs with the
  cuts below.
- **Hiding the 92 tools outside the working sets, and cutting what is behind
  them.** No agent needed them. Whether the operator does is evidence only
  the owner's instance has (the consolidation specification, K4).
- **Renaming `fence`, `generation`, `office`, `seat`.** Seven of ten agents
  guessed at them. Every stored prompt and document uses them. E2.2 takes
  `generation` out of the common path; the rest wait for the cuts.
- **Prompting agents to write notes.** Nobody used the notebook, learnings
  or runbooks, and no later session looked for them. A prompt would add words
  to every session for a habit that comments already serve.
- **The review tools.** Looked at twice, used never. E5.1 gives a check a
  place without them.
- **A conductor could not close an issue the operator filed for a builder**
  (403). Who may close what is the owner's to decide.
- **Making an unread steer louder.** The marker went unread; the refusal of
  the completion was read, and the steer was done in 40 seconds.
- **A search for "delegated to me".** The desk's delegations lane and each
  ready row's `why.delegated_to_you` already say it.

## Compatibility

- E1 widens `issue_id` from an integer to an integer or a key. `ref` leaves
  two listings and still answers. Three more names answer as `issue_id`.
- E2 makes five arguments optional: the generation, the handoff token,
  and a yield's attempted work, evidence and resume instructions (the last
  two of those only when it asks a question). A call that sends them is
  unchanged. E2.4 changes one sentence of the work context.
- E3.1 takes one key out of one MCP answer: `_etag` leaves
  `get_issue_work_context`, and `explain=true` carries it as
  `work_context_etag`. REST is unchanged.
- E4.1 changes what an MCP wait means once the session has read: with no
  `after`, or with one that is behind, it goes on from the session's place.
  `after` with `wait=0` is unchanged, and so is REST.
- E4.3 and E5 add two lanes and two moves to the desk, a key to a ready row,
  and a key and words to a completion's answer. They remove empty lanes from
  the lean desk: a script that indexes a lane of the lean desk must read an
  absent lane as empty. The full desk carries every lane, as before.
- E6.2 and E7.1 change three descriptions. E6.1, as revised, changes
  nothing that delegation does.
- E7.2 changes how one schema is listed, not what is accepted.
- E8.1 adds the project's description, and pages it links, to a work
  context whose project has a description.

Not changed: routes, tools, tables, visibility (hidden reads as missing),
what a lease is, what closes an issue, coverage floors.

## Decisions

Accepted with the specification, each reversible:

- **D54.** An issue is named by number or key wherever a tool takes one, and
  `issue`, `key` and `ref` answer as `issue_id`. To reverse: drop the
  aliases; the widened type can stay.
- **D55.** A question needs only its text.
- **D56.** The holder's generation is optional where only the holder may
  act. To reverse: require it again; the 428 still names it.
- **D57.** In MCP answers the work context's own tag is `work_context_etag`.
- **D58.** A wait continues from the session's last answer to the same read:
  with no cursor, or with one that is behind. To reverse the second half:
  answer a stale cursor at once again; `continued_from` goes with it.
- **D59.** Work completed and left open is on the desk of whoever answers
  for it: its assignee, its creator, its delegator, and its parent's
  assignee and creator.
- **D60.** Revised while building: delegating does not assign. Either verb
  alone puts the issue on a desk, and the delegator checks what comes back
  (E5.1). The first version, which made the delegate the assignee of an
  unassigned issue, left a declined or removed delegate assigned. To take
  the first version instead: assign in `issue_commands._add_contributor`
  when the issue has no assignee, and unassign on decline or removal when
  that assignment came from the delegation.
- **D61.** A project's description, and the pages it links, are part of the
  work context of each of its issues.

## Delivery

One pull request per group, merged when hosted CI is green and the local
product gate passes on its head:

1. this specification and the study, with E1, E2 and E3 (what a call takes);
2. E4 and E5 (waiting, and the desk);
3. E6, E7 and E8 (handing over, finishing, and the project's rules).

Then the same study again, with fresh agents on the smaller models, as the
acceptance test.

## Scorecard

| measure | baseline | target | now |
|---|---|---|---|
| refusals for the way a call names an issue | 12 | 0 | 0 |
| an unknown tool name is answered with one that works | no | yes | yes (3 of 3 kinds) |
| waits that re-read events already given | 41 of 68 | 5 or fewer | 0 of 44 |
| refusals while asking a one-line question | 2 | 0 | 0 |
| the wrong ETag passed to a claim | 1 | 0 | 0 |
| issues left for a check, named on the checker's first desk | 0 of 3 | every one | 5 of 5 that waited on a check; 2 closable after a passing check comment were not |
| a completion that leaves the issue open says who checks | no | yes | yes |
| an issue delegated with no assignee has someone who answers for it | no | yes | not exercised: nothing was delegated (D60, revised) |
| a seat on an issue that links no page finds the repository | asked | without asking | did not ask, but read it on another issue's link; not shown |
| the seat's tool listing | 33,992 bytes | lower | 33,758 bytes |
| a lean desk with nothing on it | 2,356 bytes | lower | 1,111 bytes |

## Acceptance

The study run again on `dc78b63`, as
[`reports/habit-acceptance-2026-11-30.md`](../reports/habit-acceptance-2026-11-30.md)
records: the same work, briefs, accounts, operator answers, steer and
overnight issues; ten sessions, eight on the mid-size model and two on the
small one. Tally 0.1 shipped with 100 tests passing.

- 259 calls, 13 refused (5%), where 243 calls had 28 refused (11.5%). The
  small model's refusals fell from 23% to 5%. None was for the way a call
  named an issue, none came from asking a question, and every unknown tool
  name was answered with the tool that works.
- No wait re-read events the session had been given, though the conductor
  sent a cursor she had already read past nine times. Waiting fell from 28% of calls to 17%.
- The conductor assigned every slice and delegated none, where she did both
  to four of five slices; she read the difference from the descriptions.
- The conductor's desk named every slice that waited on her check, each as
  her first move. It did not name two slices whose re-check had passed: a
  passing check arrives as a comment, and a comment answers a completion, so
  it sent each back to its builder instead (E5.1's rule, read too widely).
- E8 is not shown. The small-model seat found the repository without asking,
  but from a page another of its issues linked; it skipped the project
  block, which the packet carried last.

What the run found that this specification did not cover, for the next one:
a passing check comment should leave a slice closable on the conductor's desk;
the project block belongs near the top of the packet; `unlink_issues` belongs
wherever `link_issues` is; a guessed tool name that only ever means one tool
(`list_comments`) could answer as that tool; and `complete_claim` should take
the evidence strings `yield_claim` takes.

## Follow-ups (E9 to E13)

What the acceptance run found that the requirements above did not cover.
Each is small, and each answers a finding of
[`reports/habit-acceptance-2026-11-30.md`](../reports/habit-acceptance-2026-11-30.md).
Decided by the advisor's default ("go with your recs"), each reversible.

**E9. A peer's check leaves the work on the checker's desk.** E5.1 took a
slice off the desk of whoever answers for it by the ready rule's definition
of an answer, so any comment did it. A peer who passed two slices in a
comment took both off the conductor's desk, and she found them by listing
everything. Now only an act by an account that answers for the issue (its or
its parent's creator or assignee, or whoever delegated it to the completer)
takes it off `work.to_check`. A comment by anyone else still offers the issue
back to its completer, unchanged, since Athena cannot tell a passing comment
from one that says what is missing; the checker reads the comment and closes
on it or not. *Done when* a slice passed by a peer's comment stays on the
conductor's desk until she comments or closes it.

**E10. The project's rules come right after the issue.** E8's block was
serialized last, at character 5,103 of 6,746, and the seat it was for skipped
it. It is now the third key of a work context, after `issue` and
`issue_etag`, in the lean and the full packet. Nothing else moves. *Done
when* a seat on an issue that links no page finds the repository from the
project block.

**E11. `unlink_issues` is wherever `link_issues` is**: seat+knowledge and
the conductor set. A conductor blocked two checks on their slices, could not
remove the links, and filed two new issues in their place. Its arguments are
unchanged (`target_id` stays a number). *Done when* every profile that lists
`link_issues` lists `unlink_issues` (a test).

**E12. A guessed tool name that only ever means one tool answers as it.**
`list_comments` was guessed four times in the study and six in the
acceptance run; E1.3 named the right tool, and the call was made twice.
`list_comments` now runs `list_issue_comments`, and `add_comment` (guessed
once) runs `comment_on_issue`, where the session carries that tool, as
`issue` and `key` are `issue_id`. A refusal names the tool that ran. Only
names the runs logged are aliases; neither is listed. *Done when* both
answer as their tools and a session without the tool answers the name as
unknown.

**E13. `complete_claim` takes the evidence strings `yield_claim` takes.** A
builder finished with `["commit c03a86a on origin/master", "pytest: 68
passed"]` and was refused. A string is now kept as a new evidence kind,
`{kind: "note", note}`: the line in the reporter's words, naming no `scope`,
so nothing says it was run. The issue page shows it as "note · ... · no
reported scope". A `command` object is still what to send for a command
that ran. *Done when* a completion with string evidence is kept as notes and
read back the same.

**Considered and not done:**

- *Telling the pass from the fail.* A verdict on a comment would let a passing
  check skip the builder. It is a new write for one finding; E9 keeps every
  check visible to whoever closes instead.
- *A count of comments since the completion on the to-check row.* The desk's
  move opens the work context, which shows them.
- *`link_issues` with `remove`.* Cheaper in the listing (about 60 bytes where
  `unlink_issues` costs 792), and a second way to unlink in the full set.
- *A key for `unlink_issues`' `target_id`.* Nobody was refused for it; E1
  widened `issue_id` only.
- *The steer noticed by refusal, and a desk move to wait on one blocker not
  followed* (findings 6 and 7). Neither cost more than time; nothing changes.

**Compatibility.** E9 keeps a row on `work.to_check` that a third account's
act used to remove; the ready rule is unchanged. E10 reorders one optional
key of the work context; JSON readers that look up keys are unaffected. E11
adds a tool to two listings (seat+knowledge 43,018 to 43,866 bytes,
conductor 46,960 to 47,808, with E13). E12 adds two names that were refused
as unknown. E13 accepts what was refused (seat listing 33,758 to 33,814),
adds an evidence kind every reader of reports handles, and changes no stored
report. Not changed: routes, tables, visibility, what closes an issue,
coverage floors.

**Decisions.**

- **D62.** Only an act by an account that answers for an issue answers a
  completion for `work.to_check`. To reverse: drop `answerer_sql` from
  `build_to_check`'s `answered_sql` call.
- **D63.** The project block is second in the work context. To reverse: move
  the field back to the end of `IssueWorkContextOut`.
- **D64.** `unlink_issues` goes with `link_issues`. To reverse: `FULL_ONLY`.
- **D65.** `list_comments` and `add_comment` answer as their tools. To
  reverse: empty `TOOL_ALIASES`.
- **D66.** An evidence string is a `note`. To reverse: refuse strings in
  `_normalize_completion_report`; stored notes stay readable only while the
  kind is known, so keep `note` in `COMPLETION_EVIDENCE_KINDS`.

**Delivery.** One pull request, merged when hosted CI is green and the local
product gate passes on its head, then a short targeted run with fresh agents
for E9, E10 and E13 rather than the whole study again.

**Checked** on 2026-11-30, before merge, on the acceptance run's instance
running this code: two fresh sessions (the conductor on the mid-size model,
a seat on the small one with the seat set) and, set up by the operator, a
builder's completion and a peer's passing check.

- *E9 met.* The builder completed a slice, left it open, and a peer passed it
  in a comment. The conductor's first desk named it as her first move. She
  checked it against the conventions page, found the README not updated
  (which the builder's report and the peer's PASS had both missed), and kept
  it open with a comment saying so. As E5.1 was first built, the peer's
  comment would have taken it off her desk.
- *E10 met.* The seat's issue linked no page, and its tool set opens none. It
  read the clone path and test command from the project block, now at
  character 1,394 of the packet, and fixed the bug without asking.
- *E13 exercised by the setup only.* The builder's string evidence was kept
  as a note. The seat read `complete_claim`'s schema and sent objects.
- The two sessions made 20 calls, none refused. E11 and E12 were not called
  for.

