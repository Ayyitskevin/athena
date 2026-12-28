# Roadmap

Athena is mission control for a one-person agent fleet
([VISION.md](VISION.md)). This page says where it stands and what comes next,
in order.

It is short on purpose. The last roadmap listed everything built, phase by
phase, and went stale within weeks; that ledger is
[kept for the record](plans/archive/ROADMAP_2026-08.md).
[ARCHITECTURE.md](ARCHITECTURE.md) records what exists and the
[changelog](../CHANGELOG.md) records what changed.

## Where it stands (December 2026)

The operator's loop is built: direct, delegate, observe, intervene, trust.
What is not yet known is whether Athena earns its size.

- **It has not beaten a shared folder.** On the measured week of work the same
  issues land either way, and Athena costs 1.35 times as much
  ([`evals/measured/`](../evals/measured/README.md)). Its two observed
  advantages came under failure: a pushed question was answered within a
  minute, and a dying agent could not go on holding three issues.
- **There is real use, and it has not been read.** On 2026-12-24 a live board held
  812 issues, 474 of them from December, and 1,165 past claims
  ([PICKUP_SCOPE_SPEC](plans/PICKUP_SCOPE_SPEC.md)). The pilot's report
  ([plans/PILOT.md](plans/PILOT.md)) has not been run on it.
- **It is smaller than it was, and held there:** 368 routes, 108 MCP tools, 76
  tables and 70,125 lines of Python code, under a budget of 74,500 that the
  gate enforces (425, 126, 76 and about 75,000 before the cut of 2026-12-09).
- **`0.1.0a1` is released,** from source on GitHub only: the pre-release
  [`v0.1.0a1`](https://github.com/Ayyitskevin/athena/releases/tag/v0.1.0a1)
  was tagged on 2026-12-10, and nothing went to PyPI
  ([evidence](RELEASE_READINESS.md)).

The evidence for the first and third lines is in the
[third review](plans/reports/repo-review-2026-12-08.md).

## What "the best for agents" means here

Two readers are agents: the one that works *through* Athena and the one that
works *on* it. Each has measures that exist today. The targets are proposals
until the owner sets them.

| For an agent working through Athena | Today | Target |
|---|---|---|
| Issues passing hidden tests, against the folder | 63 of 64; folder 40 of 40 | No worse, on a workload nobody tuned on |
| Cost of a week, against the folder | 1.35 times (1.4 on the messier week) | 1.1 times or less, or a measured win that pays for it |
| Tool calls in a week: seats, operator | 88 and 57; folder 64 and 21 | Seats within a tenth of the folder's; the operator's halved |
| What a session reads before its first call | Seat 33,856 bytes; operator 39,074; conductor 47,853 | Never up; down by every tool the runs show unused |
| A win the folder cannot match | None measured | One or more of enforcement, scale and memory ([BOARD_SPEC](plans/BOARD_SPEC.md)) |

| For an agent working on Athena | Today | Target |
|---|---|---|
| Merges whose inner loop runs the whole suite | 22 of the last 36 | 5 or fewer, and a typical edit checked in two minutes |
| Lines of test and of documentation per line of source | 1.6 and 0.6 | Documentation at 0.3 or less, by generating it |
| JSON reads with no declared model | 22 of 103 | Only those that are not an object: a file, a redirect, a probe |
| Fields a model drops from what the code returns | 67 on 30 endpoints, each listed with a reason | None: each delivered or deleted |
| Functions over the complexity ceiling | 11, three of them the MCP registrars | None |
| Commands that take a bare actor id, or write outside a command | 25 and 20 | Down only, to none |
| A fresh agent landing a scoped change with a green gate | Not measured | Measured, then raised |

## What comes next, in order

One specification is worked at a time. Each states its measure before its
runs, closes with something removed, and stays inside the size budget, which
is the owner's to raise.

1. **Read the real board** ([plans/BOARD_SPEC.md](plans/BOARD_SPEC.md)): where its
   issues waited, which failures happened and how often, and which tools nobody
   called. No feature is built until it reports. It outranks every simulation.
2. **Then one change and at most one paid experiment,** both chosen by those
   numbers against lines written beforehand. The experiment comes from
   [plans/PROOF_SPEC.md](plans/PROOF_SPEC.md), which is paused.
3. **The contract, typed to the end.** Behaviour-preserving, so it may run
   beside 1 and 2. The work context and each surface's rows get the model the
   desk has; MCP tool schemas and the reference tables are generated from
   those models; the three MCP registrars become a table. It closes by
   deleting the prose those tables replace and the tests that pinned it.
4. **The builder's loop.** A selector fine enough that a typical edit is
   checked in two minutes, and an evaluation in `evals/` in which a fresh
   agent lands scoped changes on Athena itself: the measure of how well this
   repository serves the agents that maintain it.
5. **Then choose, on 1 and 2.** Where a win was measured, invest there:
   enforcement at the forge, the fleet at scale, or memory across weeks. Where
   only cost separates Athena from the folder, bring it to 1.1 times. If
   nothing won, cut to what was used, drop the tables nothing reads, and stop
   spending on it.

A change over 400 lines under `src/athena` is read by a second model before it
merges ([AGENTS.md](../AGENTS.md), "Records, review and evidence"). Proposed
beside it: a model that did not build a release reviews the tree before its tag.

## Not planned

Everything [VISION.md](VISION.md) refuses: multi-tenant hosting, enterprise
permissions, a workflow engine, real-time co-editing, a custom-field kitchen
sink, a block editor.

The August roadmap's goal, the good parts of a tracker, a wiki, a notebook and
a workspace in one tool, is dropped. It is wider than the vision, and Athena
is for one operator and their agents.

## How this page changes

When a step above is done, the pull request that finishes it says so here and
links the evidence. A step's specification is written when its turn comes, not
before. This page does not list what was built.
