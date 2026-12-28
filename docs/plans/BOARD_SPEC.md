# The board first: read real use, then pay for one experiment

Date: 2026-12-28. Status: **active**, by the owner's merge of #549. BR1's report is
built; the board has not been read. This is the one active specification
([AGENTS.md](../../AGENTS.md), "Records, review and evidence"). It pauses [PROOF_SPEC](PROOF_SPEC.md), which never started and stays as
the list its one experiment is chosen from. Requirement IDs begin `BR`.

## Why not run PROOF_SPEC as written

It was written on 2026-12-10, when nobody was known to have used Athena for real work.
Two things have changed.

**There is a real board.** [PICKUP_SCOPE_SPEC](PICKUP_SCOPE_SPEC.md) measured a live
instance on 2026-12-24: 812 issues, 474 of them from December with 2 still open, and
1,165 past claims. The roadmap says real use outranks a simulation. This
is more of it than PROOF_SPEC's 60 or so runs would produce, and reading it is free.

**Its runs cannot answer some of its questions.** From the rows in
[`evals/measured/results/`](../../evals/measured/README.md), Sonnet seats with hooks:

| Question | What the numbers say | So |
|---|---|---|
| Does Athena cost more on X1? (V1, in part) | 1.35 times the folder, 95% interval 1.24 to 1.49 (8 runs against 5, bootstrap) | Answered. The interval is already above V1's losing line of 1.2 |
| Does it cost more on the messier week? (V1) | 1.36 times after round two, but 2 runs against 2 | Likely the same answer again, for about $28 |
| Does Athena land better work? (V1, V2) | 63 of 64 issues against 40 of 40: no detectable difference. Telling 98.4% from 99.9% takes about 580 issues a side | These runs cannot answer it |
| Does memory win? (V5) | 3 runs against 3: the smallest two-sided p an exact rank test can give is 0.10 | It could not establish a win if every Athena run beat every folder run |
| Does scale win? (V4) | 4 against 4: the smallest is 0.03, and only if no two runs overlap | Only a very large effect would show |
| Does enforcement win? (V3) | 5 against 5: the smallest is 0.008 | Sound, if the failure is one that happens |

With the spread seen so far, 5 runs a side detect a cost difference of about 19% of the
folder's cost, four times in five. Smaller ones need more runs.

Where the X1 gap is: of the $0.73 a week, $0.45 is the operator's sessions and $0.28 the
seats'. The operator makes 57 calls to the folder's 21.

## What we expect, written before looking

The bottleneck is an answer, not an agent. Of the 11 open issues on that board judged
real, 8 were waiting on one. That is weak evidence: 11 issues, sorted by one reader, and
issues still open are the stuck ones by definition. So BR1 counts every issue, the
finished ones included, and it can prove this wrong.

## Requirements

### BR1. Read the board

One read-only script, `scripts/prune_evidence.py` extended rather than a second one. It
prints counts and durations only: no title, name, comment or path. The owner runs it on
a backup copy and decides what is shared. Every source below is already recorded, so it
needs no migration and no new event.

| Measure | From | What it decides |
|---|---|---|
| Hours from a question, and from a completion left open, to another account's answer: median, 90th percentile, still unanswered after 7 days | `activity`, claim handoffs | **Answers are the bottleneck** if the median is over 24 hours or a quarter are unanswered at 7 days |
| Each failure per 100 claims: lapsed claim, no progress, budget exhausted, denied approval, unanswered control, blocked close overridden, issue reopened | `activity`, lifecycle facts, approvals, run controls | A failure seen in **fewer than 1 claim in 100** gets no paid experiment |
| A person's acts per completed issue | `activity` | The baseline for any change to the operator's side |
| Share of claims whose run reported usage, and cost per completed issue | `usage_reported` | Below half, no cost claim is made from the board |
| Tools nobody called, by profile | the request log, if it was kept | What BR4 removes |

Run it on a backup copy:

    python scripts/prune_evidence.py <copy.db> --board --log <serve.log>

A `*` marks a number that crosses its line. The thresholds are proposals until the owner
sets them; they are not changed after the numbers are seen.

**Which column decides** (2026-12-28, written before the board was read). Issues are
reported by the month they were filed, and the columns do not mean the same thing:

- *Questions:* the `all` column. The old issues still open are where the known waits are.
- *Completions left open, and failures:* the `2026-12` column. Before `close_status`
  (2026-11-26) a completion could not close its issue, so earlier ones look left open
  when the work was finished. Lapses and stalled claims were first recorded on
  2026-11-22 and 2026-11-24, so earlier zeros mean "not recorded".

**How a wait is counted.** One still open counts as unanswered so far (a Kaplan-Meier
estimate), because leaving it out would make the waits look short. Any other account's
comment, status change, assignment or claim is an answer, as in the ready rule, and the
report says how many came from a person.

What it cannot show: whether a folder would have done worse. A guard also hides what it
prevents, because the count of refusals is in the log and not the database. So a rare
failure means "not worth paying to simulate now", never "the guard is useless".

### BR2. Build one thing

The one change the largest number in BR1 asks for, under 400 lines in `src/athena`,
inside the size budget. If answers are the bottleneck, it is what shortens an answer. If
no number crosses its line, nothing is built. It is measured on the same board four
weeks later, against BR1's figure; no movement means it is reverted.

### BR3. Pay for one experiment, at most

The board cannot supply a comparison, so this does. Take the commonest failure above the
1-in-100 line and run the PROOF_SPEC experiment that provokes it: V3 for broken rules, V4
for lapsed and lost agents. V5 is chosen only if redesigned to at least 5 runs a side.

- Five runs a side or more. The smallest effect it can detect is written first.
- Spending is capped, at a figure the owner names before the first run. Ten runs of the
  messier week are about $34; V4 costs more, and is priced from one trial run.
- If no failure crosses the line, it is not run and the money is not spent.

### BR4. Remove what was not used

A tool that nobody called on the board, nor in any recorded run, leaves its profile. If
no request log was kept, turn it on now and take this from the two weeks that follow.

## Order and end

BR1, then the owner reads it, then BR2 and BR3, then BR4. The board is read again on or
after 2027-01-24, when PICKUP_SCOPE_SPEC's own test falls due: has the untouched count
of 102 fallen?

| At the end | Then |
|---|---|
| BR3's experiment is won | Invest there, as PROOF_SPEC's table says |
| It is lost, or nothing was common enough to run | Athena's case is not enforcement or scale for this owner. Bring the operator's calls down, and cut |
| Answers got faster and work moved | That is the case. Invest in what needs a person |

## What the owner decides

1. Whether to run BR1 on the board, and what of its output may be committed.
2. BR3's spending cap.
