# Measured: the harness behind MEASURED_SPEC

The experiments in [`docs/plans/archive/MEASURED_SPEC.md`](../../docs/plans/archive/MEASURED_SPEC.md)
and [its report](../../docs/plans/reports/measured-2026-12-04.md), kept so they
can be run again against a later build. Nothing here is part of Athena or its
gate's test suite: it starts real `claude -p` sessions, which cost money and
need a Claude Code login.

## What runs

- `x1/x1.py RUN_ID --condition athena|files --port PORT`: one week of Tally
  (eight issues) for two agents (Sol, Terra) and their operator (Kevin), every
  one a headless Claude Code session. `athena` serves this checkout's Athena
  (`.venv/bin/athena-serve`) on `PORT` and a phone receiver on `PORT+1`;
  `files` coordinates through a shared folder instead. Options: `--seat-model`
  (default `sonnet`), `--op-model` (`opus`), `--no-hooks`, `--crash-after
  SECONDS` (Terra's first session; default 360, the report's runs used 45).
- `x5/x5.py RUN_ID --condition … --port …`: the messier week: three agents,
  four pool issues, Terra lost for good 45 seconds in, Kevin away for two
  rounds.
- `x1/analyze.py RUN_ID …` and `x5/analyze5.py RUN_ID …`: the comparison
  tables. `x1/patterns.py RUN_ID …` (from `x1/` or `x5/`): where an Athena
  run's calls went, the counts the specification's acceptance table uses.
  `x1/leftover.py`: sessions that stopped with their own ready work
  undone. `x1/show.py SESSION.jsonl`: one transcript, readable.

## Results kept here

`results/x1-runs.csv` and `results/x5-runs.csv` hold one row for each run the
specification and its report cite: the condition, which tree it measured, the
models, how many issues passed their hidden tests and which did not, and what
the seats and the operator cost. They were written from each run's
`metrics.json` on 2026-12-08, because the runs themselves (transcripts,
databases, logs) are not committed. A run added later adds a row.

## Before a number is claimed

Three rules. Each is here because it was broken once
([the third review](../../docs/plans/reports/repo-review-2026-12-08.md), A3
and A4).

1. **Say the measure first.** Before the first run, write down what is
   measured, on which trees, how many runs of each, and what result would count
   against the change. It goes in the specification or the pull request, dated,
   above where the results will go.
2. **Report every run.** A run that started is a row in `results/`, with its
   tree and what it cost, whether or not it helps the claim. A number in a
   report is computed from every row of its condition and says how many there
   were. Round three reported the operator at about $1.35 from three runs; all
   eleven gave $1.42. A run is left out only when the harness failed, and the
   report says so.
3. **Keep one workload unseen.** The requirements of three specifications were
   derived from Tally's transcripts and then measured on Tally, so some of what
   they gained may not transfer. A claim that a change helps agents is
   confirmed on a workload nobody read while building the change. Until one
   exists, a result says it was measured on the workload it was tuned on.

## Before running

- Build this checkout's `.venv` (`scripts/bootstrap.sh`); the harness serves
  that Athena. Set `ATHENA_CHECKOUT` to run another checkout instead.
- `TALLY_PYTHON` (default `/usr/bin/python3`) is the Python the agents and the
  CI stand-in run Tally with; it needs `pytest`.
- `MEASURED_RUNS` is where runs are written (default `x1/runs`, `x5/runs`,
  ignored by git). Each run holds every transcript, the timeline, CI and phone
  logs, the folder's git history or Athena's final database, and the hidden
  tests' score.
- `claude` must be on `PATH` and logged in. Child sessions get a scrubbed
  environment (no parent session ids) but still see the account's user-level
  setup, so `Skill` is disallowed; check that nothing personal reaches them.

Transcripts can carry whatever the sessions saw, including the account's own
details: read them before sharing, and never commit them.

## The workload and its hidden tests

`x1/base/tally.bundle` is Tally at the start of the week (TALLY-1 and 2
shipped, then Kevin's style check). `x1/issues.json` and `x5/issues.json` are
the issues; `x1/operator_decisions.md` is what only Kevin knows.
`x*/acceptance/` are the hidden acceptance tests and their scorer:

```bash
git clone -q x1/base/reference.bundle /tmp/tally-ref
/usr/bin/python3 x5/acceptance/score.py /tmp/tally-ref /tmp/ref-score.json   # every issue passes
/usr/bin/python3 x5/acceptance/score.py x1/base/tally.bundle /tmp/base-score.json  # every issue fails
```

The reference implementation (`reference.bundle`) exists only to validate the
tests; agents never see it, and should not be able to: keep runs outside this
checkout if an agent's working directory could reach it.
