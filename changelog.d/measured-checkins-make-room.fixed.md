- **The check-in table no longer fills (M7, D94).** `athena-mcp` mints a run id
  per session and checks it in, and once an agent had
  `ATHENA_AGENT_RUN_MAX_CHECKINS_PER_AGENT` (1,000) rows every new session's
  check-in was refused `409`, unseen by the agent, while the operator's card
  read each healthy claim as `checkin_missing`. On a three-year ledger every
  seat was full and 0 of 51 new check-ins were accepted. At the ceiling a new
  run now replaces the agent's oldest check-ins among runs holding no live
  lease, in the same transaction, so 51 of 51 are accepted and the claim reads
  `reporting_recently`. The ceiling still bounds the table; a new run is
  refused only when every row that could make room belongs to a run holding a
  live lease. The activity log keeps every run's events either way.
