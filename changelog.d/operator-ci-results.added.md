- CI results on the claim (operator specification O6). A forge source now also
  takes GitHub's workflow-run and check-suite events: one whose head branch or
  head commit names an issue is kept as that issue's newest result for that
  check on that commit (migration 0100), never as a trail row. The work context
  gains `ci` (the newest commit's checks combined, the commit, branch, source
  and each check, bounded to 10), shown on its browser page too, and the desk's
  to-check row gains `ci` (state, commit, source), its next move saying "its CI
  says failure on …". A late delivery of an older report replaces nothing;
  GitHub Actions' own suites are left to their workflow runs. Nothing decides
  anything from a result. Docs: FORGE.md "CI results".
