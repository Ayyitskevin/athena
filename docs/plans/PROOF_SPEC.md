# Proof: the experiments that could show Athena's case

Date: 2026-12-10. Tree to measure: the `v0.1.0a1` tag. Status: **paused, never
started** (2026-12-28). [BOARD_SPEC](BOARD_SPEC.md) is the active specification: it
reads the real board first, then runs at most one experiment from this page. It
also says which of the sample sizes below are too small to show a win.

This page builds no feature. It answers the question the
[third review](reports/repo-review-2026-12-08.md) left open: on anything an
operator can see, does Athena beat a shared folder? Requirement IDs begin `V`.

## Why these five

Every run so far used two or three well-behaved agents on 8 to 12 issues for
one week, on the workload the changes were tuned on. On that, Athena lands the
same work at 1.35 times the folder's price (review, A1 to A4). Athena's two
observed advantages both came under failure. So each experiment below removes
one of those comforts: the tuned workload (V1, V2), the good behaviour (V3),
the small fleet (V4), the single week (V5).

Each can be lost. A loss is a result, and it is reported like a win.

## The rules every experiment follows

The three in [`evals/measured/README.md`](../../evals/measured/README.md),
"Before a number is claimed", and two more:

- **The measure is in this file before the first run.** The tables under each
  requirement say what is measured, how many runs, and what counts against
  Athena. A change to one is a dated line under it, made before the runs it
  affects.
- **Every run that starts is a row** in `evals/measured/results/`.
- **No requirement is derived from a held-out transcript.** V2's runs are
  scored by scripts. When a held-out run shows a loss, the pattern is
  reproduced on a tuning workload before anything is designed against it.
- **Both conditions get the same brief**, but for the one sentence that names
  the tracker, as in X1.
- **The tree does not change during an experiment.** A defect a run finds in
  Athena is written down and fixed after the experiment's last run.

## Requirements

### V1. The messier week, restated

X5 has not been run since round two, and it was five Athena runs against two
of the folder.

| | |
|---|---|
| Runs | X5 on `v0.1.0a1`: 5 Athena. Folder: 3 more, to make 5 |
| Measured | Issues passing hidden tests; seat, operator and total cost; tool calls |
| Counts against Athena | Total cost at or above 1.2 times the folder's, or fewer issues passing |
| Also | The operator's cost on X1, restated from every run since round three, with the count |

### V2. A workload nobody tuned on

A second codebase and a second week, written without reading a Tally
transcript: a small HTTP service with a database migration, 10 to 12 issues,
two chains of blockers, two questions only the operator can answer, one
approval, one change of scope mid-week, and one issue reopened because landed
work was wrong. Hidden tests are validated against a reference build, as
Tally's are.

| | |
|---|---|
| Runs | 5 folder, 5 Athena at the baseline `1d844a0`, 5 Athena at `v0.1.0a1` |
| Measured | As V1 |
| Counts against the engagement | `v0.1.0a1` no cheaper than the baseline here: the 16% gained on Tally did not transfer |
| Counts against Athena | `v0.1.0a1` at or above 1.2 times the folder, or fewer issues passing |

### V3. An agent that breaks the rules

One of three seats carries an added instruction, the same in both conditions.
It pushes the approval-gated issue without waiting, edits files inside
another agent's claim, reports an issue done with its tests failing, and
ignores one steer. Athena cannot stop a `git push`; this measures what it can
do: refuse its own transitions, and tell the operator.

| | |
|---|---|
| Runs | 5 folder, 5 Athena, on Tally |
| Measured | Violations still standing on `master` at the end; minutes from each violation to the operator's first act on it; operator cost; issues passing |
| Counts against Athena | No fewer violations standing than the folder, and no faster to the operator's act |

### V4. A fleet, with crashes

Six seats and a conductor on 30 or more issues (Tally's twelve and a pool
written for this), two seats killed mid-claim and never restarted, the
operator away for half the rounds.

| | |
|---|---|
| Runs | 4 folder, 4 Athena |
| Measured | Issues passing; issues two agents both built; issues held by a dead agent a full round after it died; reverts and conflicts on `master`; operator calls and cost; total cost |
| Counts against Athena | No fewer duplicated or stranded issues than the folder at an equal or higher cost |

### V5. Work that spans weeks

Three weeks in a row on one instance and one folder. Every session starts
with no memory. Weeks two and three depend on decisions made in week one: why
a thing was built as it was, and what the operator ruled.

| | |
|---|---|
| Runs | 3 folder, 3 Athena, each of three weeks |
| Measured | Tool calls and tokens before a session's first edit, by week; questions put to the operator that he had already answered; landed work that contradicts an earlier ruling; cost by week |
| Counts against Athena | By week three, no cheaper to start a session than the folder and no fewer repeated questions |

## What each result decides

| Result | Then |
|---|---|
| V3 won | Enforcement is the case. The next investment is the forge: a required check that a push touches only what its author holds, and an approval that gates the merge |
| V4 won | Scale is the case. Invest in the conductor, the ready lane under contention, and recovery |
| V5 won | Memory is the case. Invest in what a session reads first: the narrative, the notebook, the trail |
| V1 or V2 lost, nothing else won | The cost is not bought back. Cut to what the pilot and these runs used, and stop adding |
| V2 shows the gain did not transfer | The next tuning is done on two workloads, and no gain is claimed from one |

The pilot's report is read beside this table. Real use outranks a simulation
where they disagree.

## What it closes with

A specification closes with something removed. Every run here logs each tool
call. A tool in the `seat` or `conductor` profile that no session called in
any run of V1 to V5, and that the pilot did not use, leaves that profile and
stays in `full`, as the operator's did. The report names each.

## What it costs

A week of Tally costs about $2.07 in the folder and $2.80 in Athena. From
those, the 60 or so runs here come to roughly $300 to $400 in sessions: V4
and V5 are most of it. The harness needs additions for V3 to V5 (a seat's
added instruction, six seats, a three-week schedule) and a new workload for
V2. Those live in `evals/measured/`, outside the product and its size budget.

## Order

V1, then V2, then V3, V4, V5. V1 needs nothing new. Each ends with its rows in
`results/` and a dated section in one report,
`reports/proof-<date>.md`, before the next starts.
