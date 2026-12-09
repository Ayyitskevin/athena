- **No write skips an issue's own rules any more.** Automation rules wrote to
  issues through a path that skipped the creator-or-assignee rule, the
  approval gate and the budget, for one internal account. That path is removed
  with the rule engine: every issue write now goes through the same checks.
  The run-id prefix `automation:` stays reserved, so a client cannot file a
  new event under a run a past rule made.
