# Athena, in conversation: every ask reaches the one it is for

Date: 2026-11-28. Baseline: `d116910` (`main` after the consolidation, #499).
Status: **specified; decisions accepted by the owner's delegation of
2026-11-28 ("build up the spec then build it"). Built: Q1, Q4, Q5, Q7 (#500);
Q2, Q3 (#501); Q6 (#502); Q8, the acceptance run and its two fixes (#503).
Complete.**
Requirement IDs begin `Q`. Decision IDs continue the consolidation
specification's, from D41.

## Why this specification

The consolidation made Athena faster to change and finished its two front
doors. This program comes from using it. A mock run on `d116910` put a fresh
instance in front of one operator in a browser and three agents that had never
seen Athena (a conductor and two seats), each with nothing but the MCP server:
107 tool calls over a small repository, six issues and one outcome.

The work itself went well. The conductor sliced the outcome in 11 calls with
no prompting. The path fence held two seats off one file: the second was
refused `fence_overlap`, waited on the first's issue and claimed 15 seconds
after it was released. A gated close reached the dashboard and the approval
flowed back. Every refusal was corrected in one retry.

What failed was the conversation. Four times one side said something to the
other and it did not arrive, or arrived where nobody was looking:

1. An agent asked the operator a question as a comment ("@Kevin ... I will not
   start until you answer"). The attention card showed nothing asked.
2. The operator steered a run. The agent completed its claim 9 seconds later
   without seeing the steer, and read it 140 seconds after it was sent, only
   because a rejection note told it to look.
3. The operator rejected a close with "do this first, then ask again". The
   agent did it and asked again three times. Each attempt was answered with
   the old rejection, and no new request was made. The operator closed the
   issue by hand.
4. Every sub-issue of the outcome was done. The outcome stayed open, and the
   conductor's desk said only "an issue you could claim now".

Each of the four has a working mechanism in Athena already. None needs a new
route, tool or table: the ask has to show up where the other side is already
looking.

## Principles

1. **An ask shows up where its reader already looks.** For an agent that is
   the answer to its next call and the desk. For the operator it is the
   attention card and the page that lists the thing.
2. **Whoever asks in a way that will not arrive is told so, with the call that
   will.** Nothing is dropped silently.
3. **No new route, tool or table.** One column and one response header are
   added, both named under Compatibility.
4. **Every item is measured on the mock run before and after**, by fresh
   agents that have read nothing but the server.

## Measured on the baseline

| measure | value |
|---|---|
| tool calls in the mock run | 107, by three agents |
| a question to the operator, asked the way a fresh agent asked it | a comment; 0 on the attention card |
| a steer sent while the agent worked | read after 140 s; the claim completed 9 s after it was sent |
| asks possible after "not yet, do this first" | 0; three retries answered with the old rejection |
| an outcome with every sub-issue done | stays open; no surface offers it |
| where the answer to a blocking question is, at pickup | the full work context only |
| calls refused for a limit or a shape | 8 of 107: `ref` on a tool that takes `issue_id` (4), `wait` over 25 (2), the report's `verdict` and `findings` (2) |
| operator steps to answer a listed question | leave the panel, open the issue, comment |
| operator steps to steer a claim | Mission Control, the run's lineage, below two other forms |

## Requirements

### Q1. A question reaches the operator

The path exists: yield the claim with `reason=needs_input` and a
`blocking_question`. It puts the question on the attention card, holds the
issue out of the ready lane until someone answers, and hands the answer to
whoever resumes. A fresh agent did not find it, because nothing it reads
names it as the way to ask.

**Q1.1 The server instructions say how to ask.** One paragraph: to ask a
person something you need answered, claim the issue and yield it with the
question; a comment informs, and reaches nobody's list of things asked.
`yield_claim`'s description opens with asking.

**Q1.2 A comment that asks is told so.** When an agent's comment addresses a
person, the comment is posted as before and its answer carries `next`: the
`yield_claim` call when the agent holds the issue, the `claim_issue` call when
it does not, with a hint saying a comment is not an ask. Addressing a person
is `[[user:N]]` of an account that is not an agent, or `@` and the first word
of such an account's name: the fresh agent wrote `@Kevin`, which is not a
mention and notifies nobody. An agent's comment that addresses no person, and
any person's comment, answer as before.

*Done when* a fresh agent with a question it must have answered puts it on the
attention card in the acceptance run, and a test holds the `next` of a
mentioning comment in both cases.

### Q2. A steer reaches a working agent

A run control is read today only by an agent that opens its desk or lists its
controls. An agent in the middle of a task does neither.

**Q2.1 A control addressed to your run rides on your next answer.** While a
run control for the request's own run is unacknowledged and unexpired, every
authenticated answer to that run carries the response header
`X-Athena-Asked` (the control's id, its kind and how many there are). The MCP
client turns it into `_asked` on the answer, with `next`: the
`acknowledge_run_control` call that returns the operator's text. The text
itself never travels in a header. A request that names no run, or another
run, carries nothing. The header says what is true when the answer is sent:
the acknowledgement's own answer does not carry it, and a parked
`wait_for_events` looks again as it wakes.

**Q2.2 A claim is not completed over an unread control.** `complete_claim` by
the holder is refused `run_control_unanswered` while a control for the
completing run is unacknowledged, with `next` naming the acknowledgement. The
lease is kept. This is the rule an open claim handoff already has in the same
place. Clearing a lapsed row, and an administrator's release, are unchanged.

*Done when* the acceptance run's agent reads a steer sent mid-task before its
claim is complete, with no hint from any other channel.

### Q3. "Not yet" is an answer an operator can give

A rejection is permanent for that exact intent, by design: an agent must be
able to stop. The operator had no way to say "not yet".

**Q3.1 A third decision: send back.** `send_back` needs a note. The request
is settled as rejected and marked `ask_again`.

**Q3.2 It is delivered once, then the intent can be asked again.** The
requester's next attempt at the gated write is refused 409
`approval_sent_back` with the note, and that delivery is recorded. The attempt
after it is an ordinary ask: 202 `approval_required` and a new pending
request. The 409 is not an Idempotency-Key's receipt, so a retry under the
same key runs again. A plain rejection stays permanent and its page says so.

**Q3.3 The operator's page has the third button**, beside Approve and Reject,
wherever a request is decided: the agents page and the command palette. The
decision is recorded as its own event, `approval_sent_back`.

**Q3.4 The note is where the requester looks, until it is read.** Added
after the acceptance run: the seat that was sent back learned of it from an
event that said only "issue.close (approval #2)", and made four reads before
it guessed that repeating the refused call would answer with the note. Until
that one 409 is given, the request is on the requester's desk
(`work.waiting_on_operator`, `sent_back: true`, with the `decision_note`), the
desk's `next` says to do what the note asks and make the call again, and the
`approval_sent_back` event's detail says where the note is. Reading the desk
is not the delivery: the next attempt still answers 409 once, and that is what
the trail records as read.

*Done when* the acceptance run's agent, sent back with a note, does what the
note says and gets a new request the operator approves.

### Q4. A finished outcome is offered for closing

**Q4.1 The desk names it.** An open issue the reader created or is assigned,
with at least one sub-issue and every sub-issue done, is a desk `next` move:
"every sub-issue of issue #N is done; check it and close it", naming
`get_issue_work_context`. It ranks after a review request and before "an
issue you could claim now". The operator's side already has it: the
notification "finished the last open sub-issue".

*Done when* the acceptance run's conductor closes its outcome without being
told to look.

### Q5. The answer travels with the question

**Q5.1 Pickup carries the question and its replies.** The ready lane's
`open_handoff`, and the pickup answer's, carry `blocking_question`, `replies`
and `replies_total`, in the shape an open handoff has everywhere else. They
gave only a token and a pointer.

**Q5.2 The desk says a question was answered.** A reader's own open question
that another account has answered since is marked `answered` in
`waiting_on_operator` and is a desk `next` move: "your question on issue #N
has an answer". It waits on the reader now, not on the operator.

*Done when* a seat that asked reads the answer in the answer to its pickup,
in the acceptance run and in a test.

### Q6. The operator's pages, where the hand already is

**Q6.1 Answer a question where it is listed.** Each row of the questions
panel has an answer box. It posts a comment on the issue, which is what
answers the question.

**Q6.2 Steer from the claim.** The issue page of a claimed issue, and its
Mission Control row, link to the steer form for the claim's run (on the issue
page: the holder's newest tagged event on that issue). On the run's page the
controls come before the learning forms.

**Q6.3 An empty dashboard says where to start**: create an agent, create an
issue, assign it.

**Q6.4 A new token is shown at the top of the page, in a panel**, not below
two others.

**Q6.5 Words for the last raw identifiers.** A claim's "lexical, root
unknown" fence and a completion's generation hash read as words, as a claim
does since K3.2, and a history line says its verb in words ("asked for
approval", "set parent"). The Now queue's link on a claim row is named for
where it goes ("Runs of this agent"); the issue is the row's subject, linked
beside it.

*Done when* the owner has before and after screenshots of each, and the page
tests hold them.

### Q7. Limits a tool states before it refuses

Eight of the 107 calls were refused for a limit or a shape. Reading each one
left two things to change.

**Q7.1** `wait_for_events` states its 25 second ceiling in its description.
The schema carried it; two calls asked for 60.
**Q7.2** `examples/desk_loop.md` is the loop as it is now.

**Q7.3** A write that takes neither `idempotency_key` nor `if_match` does
not carry the one-line pointer to their rules. Added after the acceptance run:
two fresh agents read "Retry keys and ETags: see the server instructions" on
`advance_desk_cursor` as "takes idempotency_key", passed one and were refused.
Eleven tools lose the line; the 59 that take a key or a tag keep it.

*Done when* no call in the acceptance run asks to wait longer than 25
seconds.

### Q8. A session checks in for itself

No agent in the mock run sent a check-in, and nothing told one to. After
`ATHENA_AGENT_RUN_STALE_SECONDS` (90) each claim read "missed its check-in"
on the operator's card, so the card flagged every agent that was simply
working.

**Q8.1** While an `athena-mcp` process has a run and has made a write under
it, the process checks that run in on a timer
(`ATHENA_MCP_CHECKIN_SECONDS`, 45). A check-in then means what the card says
it means: the session that holds the claim is alive. A session that dies stops
checking in and is flagged within the threshold, not at the lease's end. `0`
turns it off. A session that only reads sends none, and neither does a
person's: a check-in is an agent's, and the account is read once so no
refusal is recorded against a person. A 401 or 403 ends the check-ins; any
other failure is tried again at the next beat and never raised.

*Done when* a claim held by a live session is not flagged in the acceptance
run, and a test shows the check-ins stop with the process.

## Considered and not done

- **A new "ask" tool.** `yield_claim` already is one; a second way to ask
  would be a second thing to keep true.
- **Counting an agent's mention as asked of the operator.** The attention
  number is decisions that wait. An inbox row says something happened. Q1.2
  moves the ask to the path that waits.
- **Showing run-control events to the addressed agent in the event feed.**
  It is a change to who may read what, and Q2.1 delivers the control without
  one.
- **A wait that ignores the waiter's own events.** A wait drains from a
  cursor; an agent that advances the cursor does not see them twice.
- **`ref` on every tool that takes an issue.** Four calls passed `ref` to a
  tool that takes `issue_id`. Each agent had just read the issue by `ref` and
  held its id; the refusal named `issue_id` and the next call sent it. Taking
  `ref` everywhere adds to every listing an agent reads, to save a call that
  is already corrected in one.
- **Restating the report's vocabulary.** Two calls sent `verdict: "met"` and
  a list for `findings`. The listing states both ("One of PASS,
  PASS-WITH-NOTES, HOLD, or BLOCKED"; "Counts keyed P1, P2, P3"), and each
  refusal was corrected in one call.
- **A hint on an empty `list_fleet_seats`.** A list answer has four keys.

## Compatibility

- Q1.2 adds `next` to the answer of an agent's comment that mentions a person.
- Q2.1 adds the response header `X-Athena-Asked`, and `_asked` on MCP answers.
- Q2.2 refuses a completion that was accepted: 409 `run_control_unanswered`.
- Q3 adds the decision `send_back`, the refusal `approval_sent_back`, the
  field `ask_again` on an approval, and the column
  `approval_requests.ask_again` (a forward migration).
- Q4.1 and Q5.2 add desk `next` moves; Q5.2 adds `answered` to a reader's own
  question.
- Q5.1 adds three fields to the ready lane's and the pickup's `open_handoff`.
- Q8.1 makes `athena-mcp` send check-ins without being called.
- Q3.4 adds a requester's sent-back, unread requests to its own
  `work.waiting_on_operator` (counted in `total`), a desk `next` move with no
  tool, and a clause to the `approval_sent_back` event's detail.
- Q7.3 removes one line from the descriptions of eleven tools.

Not changed: routes, tools, tables, visibility (hidden reads as missing), a
plain rejection (permanent), coverage floors.

## Decisions

Accepted by delegation, each reversible:

- **D41.** Asking stays one path (yield with a question). A comment that
  looks like an ask is answered with that path, not treated as one.
- **D42.** A control is delivered on answers to its own run only, by a
  header, never in the feed.
- **D43.** An unacknowledged control refuses the completion of its run's
  claim. To reverse: remove the check; Q2.1 still tells.
- **D44.** "Send back" is a rejection that may be asked again after one
  delivery; a plain rejection keeps its meaning.
- **D45.** A finished outcome is offered to whoever owns it, on the desk.
  Nothing closes an issue by itself.
- **D46.** A session's own process checks its run in. To reverse: the
  setting.

## Delivery

One pull request per group, merged when hosted CI is green and the local
product gate passes on its head:

1. this specification with Q1, Q4, Q5, Q7 (the agent's side, no schema);
2. Q2 and Q3 (the header, the refusal, the migration, the third button);
3. Q6 (the operator's pages);
4. Q8.

Then the mock run again, with fresh agents, as the acceptance test.

## Acceptance run

2026-11-29, on a fresh instance running the code of all four groups: one
operator in a browser, and four sessions of agents that had never seen Athena
(a conductor, two seats, and a second conductor session later), each given
only its MCP configuration and one sentence. The same outcome as the mock
run: three slices of a small pricing library, one of them gated on the
operator's approval to close. The host stopped the run for 2 h 33 min in the
middle (00:14 to 02:46 UTC); the same seat resumed it. 112 calls.

What happened, by requirement:

- **Q1.** The seat asked with a `needs_input` yield (00:12:39). The attention
  card read "Questions waiting on you 1" and the Now queue carried it.
- **Q6.** The operator answered from the questions panel in one step and
  landed back on it, the row reading "answered, waiting on the agent". The
  steer was sent from the claim on the issue page, where Run controls was the
  first panel. On first sign-in the dashboard said where to start, and the new
  agent's token was the first panel on the page.
- **Q5.** The seat's next desk opened with "your question on issue #4 has an
  answer", and `claim_next_ready` carried the question and the reply.
- **Q2.** The steer was stored at 00:13:18, rode on the seat's next two
  answers at 00:13:21, and was acknowledged at 00:13:25. Its line is in the
  slice's commit.
- **Q3.** The close was sent back with a note; the seat read it (one 409),
  added the test the note asked for, asked again, and the new request was
  approved.
- **Q4.** A fresh conductor session's desk opened with "every sub-issue of
  issue #1 is done; check it and close it". It checked the three slices and
  the tests, and closed the outcome.
- **Q7.** No wait asked for more than 25 seconds (17 waits), and no call
  passed `ref` where `issue_id` is taken.
- **Q8.** Every session that wrote checked its run in until its process
  ended, and no claim of a live session was flagged.

Five of the 112 calls were refused (the mock run: 12 of 107). One was the
note's own delivery, by design. One was a control that had expired while the
host was down. Three were for a shape: a report's `subject` given as a string,
and the retry key passed to `advance_desk_cursor` twice.

What it found, and what was done:

- **Fixed in this change:** the note of a sent-back request was readable only
  by repeating the refused call (Q3.4); the retry-key pointer on tools that
  take no key (Q7.3); and a delegation's `next_after_complete`, which told an
  MCP agent to "PATCH the issue status" where `complete_claim` takes
  `close_status`.
- **Fixed after it (#504):** a lapsed lease on an issue that is still open.
  The desk said "clear it", clearing is a completion, and a completion is not
  offered back to its completer, so a seat that came back from the outage
  cleared its row as told and was then answered `nothing_ready` for its own
  unfinished issue. The desk's move now leads back to the work
  (`get_issue_work_context`, then `claim_issue` again: the claim replaces the
  lapsed row), and the answer of a clearing says that pickup will not offer
  the issue back and what does take it.
- **Read again and left as they are, each with its reason:**
  - `warnings: ["context_clipped"]` on a work context whose every section
    says `clipped: false`. A text excerpt was cut and says so beside it
    (`truncated: true`, with `total_chars`); `docs/WORK_CONTEXT.md` defines
    the warning as either. Nothing was lost: the cut event carried its
    structured report in full.
  - `create_issue` does not echo the delegates it was given. Its description
    says the parts "apply in the same call, all or nothing", so a 201 is the
    echo; repeating them would add to every create answer.
  - Tool descriptions name documents by repository path, which does not say
    whether an agent can read them over MCP. No call was spent on it, and
    each way to settle it adds something (four more packaged documents, or
    bytes in the instructions every session reads).
  - The conductor's desk said "close it" of an outcome it also listed as not
    offered. Both are true: not offered is about `claim_next_ready`, and the
    move names the issue directly.
- **For the next specification (recovery):** a control that expires
  unanswered is on no desk afterwards, and an acknowledged control cannot be
  completed once it has expired. The seat did what the steer asked and could
  not say so.

## Scorecard

| measure | baseline | target | now |
|---|---|---|---|
| a fresh agent's question on the attention card | 0 of 1 | every one | 1 of 1 |
| steer sent mid-task, read before the claim completes | no (140 s, after) | yes | yes: told in 3 s, acknowledged in 7 s |
| asks possible after "not yet" | 0 | 1 | 1 (a new request, approved) |
| finished outcome offered for closing | no | yes | yes: the owner's first move |
| the answer to a question, at pickup | work context only | in the pickup answer | in the pickup answer, and first on the desk |
| waits refused for asking over the ceiling | 2 | 0 | 0 of 17 |
| operator steps to answer a listed question | 3 | 1 | 1 |
| working claims flagged "missed its check-in" | every one after 90 s | none while the session lives | none |
