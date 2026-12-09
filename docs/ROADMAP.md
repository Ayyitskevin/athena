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
- **Nobody has used it for real work.** The pilot kit is ready
  ([plans/PILOT.md](plans/PILOT.md)) and the pilot has not started.
- **It is large for one operator:** 425 routes, 126 MCP tools, 76 tables and
  about 75,000 lines of Python code.
- **Nothing has been released.** `0.1.0a1` waits on the owner's checklist.

The evidence for each line, and a ranked list of 29 things to do about them,
are in the [third review](plans/reports/repo-review-2026-12-08.md).

## What comes next, in order

1. **Prove it before building more.** No new features until the pilot reports.
   Start the pilot on real work and tag `0.1.0a1`. Run the experiments that
   could show Athena's case, which none so far could: an agent that breaks the
   rules, a fleet of six or more with crashes, and a workload nobody tuned
   against.
2. **Cut by what the pilot shows.** Delete the parked subsystems nobody reached
   for, and shrink the operator's tool listing to what was used. The targets
   are under 100 tools, an operator listing under 40 KB, and code no larger
   than today. The gate holds the last one: `[budget]` in
   `scripts/surface_counts.toml`.
3. **Improve structure only where work touches it.** Split the few oversized
   functions, type the answers agents read most, and generate documents from
   code where they are kept true by hand.
4. **Then choose.** If enforcement or scale wins in step 1, invest there. If
   nothing wins, Athena is a well-made personal tool: keep it small and stop
   spending on it.

## Not planned

Everything [VISION.md](VISION.md) refuses: multi-tenant hosting, enterprise
permissions, a workflow engine, real-time co-editing, a custom-field kitchen
sink, a block editor.

The August roadmap's goal, the good parts of a tracker, a wiki, a notebook and
a workspace in one tool, is dropped. It is wider than the vision, and Athena
is for one operator and their agents.

## How this page changes

One specification is worked at a time and each closes with something removed
([AGENTS.md](../AGENTS.md)). When a step above is done, the pull request that
finishes it says so here and links the evidence. This page does not list what
was built.
