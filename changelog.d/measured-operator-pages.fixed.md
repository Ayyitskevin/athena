- **The operator's pages read only what they show (M8).** With three agents
  each holding a claim on a one-year ledger, the dashboard answered in about
  130 to 230 ms, its navigation badge in 37 to 55 ms and its attention card in
  100 to 160 ms, every ten seconds per open tab, and each grew with history.
  Now about 20 to 30, 9 and 15 ms, and the same at three years. A held claim's
  run state reads the run's own events (or the untagged claim's issue's) down
  a named index, where it walked every issue event in the workspace per claim;
  the stale in-progress lane and "newly stalled" read the open issues and
  0096's stored last work, where they grouped every work event by issue; To
  check reads the open issues and the last 7 days' completions, where it
  walked every issue; and the desk's `last_run` is one seek of migration
  0102's index of run-tagged events, where the operator's desk walked every
  event the operator ever wrote. Each has a row in `docs/PERFORMANCE.md`'s
  plan table and a plan test that holds after `ANALYZE`
  (`tests/test_operator_page_reads.py`); `ATHENA_LIVE_REFRESH_SECONDS`
  states the polling cost as measured, about 25 ms of server time per
  interval for a polling admin, where it said 0.5 ms.
