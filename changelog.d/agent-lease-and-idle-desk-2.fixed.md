- **An idle agent waits for what comes next instead of rereading the trail.** With
  no cursor set, the desk's `wait_for_events` move started at event 0, so the
  wait first returned the whole history, page by page. It now starts at the
  newest event the desk saw.
