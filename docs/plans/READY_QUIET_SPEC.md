# Quiet work is not offered as ready

Status: Proposed, 2026-12-24. Written and built on the owner's request of that
date to specify improvements from failures observed on a live instance. The owner
has not ruled on the rule itself or on its 14 days.

It is worked before the pilot reports, at the owner's request. The instance
measured here is the pilot's own evidence: 812 issues, 474 of them in December,
1,165 claims by nine agent accounts.

## The problem, measured

On 2026-12-24 every open issue on that instance (104) was read against its
repository and sorted by hand: 68 were already finished, 25 were no longer
wanted, 11 were real work. Then the product's own code was run on a copy of the
same database.

| What an account's ready lane offered | Offered | Finished | Not wanted | Real work |
|---|---|---|---|---|
| The agent with most of the backlog (administrator) | 44 | 34 | 7 | 3 |

The first five, which `claim_next_ready` would hand out in order, were all
finished or not wanted. A returning agent would have spent its first sessions
redoing them.

## What does not tell finished work from real work

Tested against the 104 labels, where answering "finished" every time is right
65% of the time:

| Signal | Issues | Right |
|---|---|---|
| The newest settlement is a completion | 46 | 70% |
| The status is in progress | 25 | 76% |
| Never claimed | 33 | 82%, and it misses 41 of the 68 |
| A pull request or commit the forge landed on it | 0 | no data |

A completion was wrong 14 times in 46. So nothing here closes an issue, and
nothing labels one "finished". Athena cannot know.

## What does tell

Age. For each of the 1,165 claims in the trail, the time since the event before
it on the same issue:

| Idle at least | Claims | Share |
|---|---|---|
| 1 day | 18 | 1.5% |
| 7 days | 3 | 0.3% |
| 14 days | 1 | 0.1% |
| 30 days | 1 | 0.1% |

Work that is picked up is picked up soon. The answer does not hang on the
number: 14, 21 and 30 days each hold back the same 43 of the 44 rows above.

## The change

The ready rule gains a seventh condition: **something happened to the issue in
the last 14 days.** Anything recorded on it counts, by anyone: a comment, an
assignment, a delegation, an edit, a claim. So does anything recorded on an issue
that blocks it, or work that waited a month on a blocker would be held back the
moment the blocker closed. An imported event counts from when it arrived.

- `claim_next_ready`, the desk's ready lane and `is:ready` share it, as they
  share the rest of the rule.
- Held-back work is listed, never hidden: `work.waiting_on_operator.not_offered`
  gives it the reason `gone_quiet`, in claim order after the rows that await an
  answer; `quiet_total` counts it, and `is:quiet` lists all of it.
- An empty pickup says so (`quiet_total`), and so do an idle desk and the text a
  session starts with, with what to do: close what is finished, comment on what
  is still wanted.
- One comment offers it again. A direct `claim_issue` always works.
- `ATHENA_READY_QUIET_DAYS` sets the days. `0` turns the rule off.

No migration, table, route or tool.

Known limits: removing a block link from the blocker's side is recorded on the
blocker alone, so the issue it freed stays quiet until somebody acts on it. An
act on a hidden issue that blocks yours can make yours ready again, which says
that something happened there and nothing of what.

## Measured after

The built rule on the same copy of the database, and every claim in the trail
replayed against it at the moment it was made:

| | Before | After |
|---|---|---|
| Offered to the agent above | 44 (3 real) | 1 |
| Offered to the owner | 85 | 1 |
| Past claims it would have held back | | 1 of 1,165 |

The one row left is finished work, 13 days old, and goes quiet a day later.

## What would prove it wrong

- **It holds back work somebody wanted.** Three of the 43 rows were real. Each
  costs one comment. If more than one held-back row in ten is offered again by a
  comment in the first month, 14 days is too short.
- **The pile is ignored.** If `quiet_total` does not fall in a month, naming the
  pile was not enough, and the operator needs it on the attention card.

The limit of this evidence: one operator, one instance, and the threshold was
read from the same claims that chose it.

## Measured, and not built

| Failure seen | Why it is not built here |
|---|---|
| Completed issues left open: 47 filed before December | Already fixed by `close_status`: 1 of the 472 completed in December |
| No "dropped" outcome (25 issues) | A project can already add a status of that name in the done category |
| 32 of 517 completion calls refused for their format | The schema already publishes the format, and callers corrected themselves within seconds |
| Closing many issues met the rate limit | `POST /issues/bulk` already does it in one call |
| A failure outside Athena that nobody was told of | Athena can already push to a phone (`ATHENA_NOTIFY_URL`). Which channel to use is the owner's choice, not code |
| An operator approving a list of closes at once | One occurrence |
