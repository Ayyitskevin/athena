- **An issue no longer has a sprint.** Nothing in Athena made or ran a sprint
  after the sprint pages were removed, so an issue's sprint is gone from every
  surface too: the issue page and its placement form, the issue list's and
  board's sprint filters, the dashboard's count of active sprints, `sprint_id`
  on issue reads and writes, `set_issue_placement`'s and
  `bulk_update_issues`' `sprint_id` argument, and the `sprint:` query term. A
  request that still names one is refused, not ignored: an edit, a bulk update
  or a placement with `sprint_id` answers 422, as do `GET /issues?sprint=` and
  `q=sprint:...` (`invalid_query`, atom `sprint`). The browser's list and
  board drop a bookmarked `sprint` filter and show everything.

  Nothing was deleted from a database. The `sprints` table and
  `issues.sprint_id` keep their rows, an issue's history still shows the
  sprint changes it had, and a project's export and import still carry its
  sprints in the same bundle format. An export leaves out a sprint that is not
  the project's own, which only a database written before 2026-07-11 can hold,
  so that its bundle still imports.
