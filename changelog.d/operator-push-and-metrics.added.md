- **What needs the operator reaches them (operator specification O4).** Set
  `ATHENA_NOTIFY_URL` to an ntfy topic, or to a Slack-compatible incoming
  webhook with `ATHENA_NOTIFY_FORMAT=slack`, and Athena pushes each approval
  waiting, question for the operator, run control that expired unread and
  lapsed claim once, as a line with a link (`ATHENA_PUBLIC_BASE_URL`). A
  backlog of more than five is one counted message; a failed send is tried
  again on the next pass. `GET /metrics` serves the attention card's counts,
  the parked subsystems and the build in the OpenMetrics format, to a
  Prometheus scraper holding `ATHENA_METRICS_TOKEN` (which reads that route
  and nothing else) or to an administrator's token.
