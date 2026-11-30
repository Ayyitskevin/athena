- **An MCP wait goes on from where the session is.** `wait_for_events` with
  no `after` continues from the session's last answer to the same filters,
  and a wait (`wait` above 0) whose `after` is behind that place goes on from
  it too, saying so with `continued_from`. A loop that sends the same cursor
  again now parks until something new lands; it used to be answered at once
  with events it had been given (41 of 68 waits in the habit study). To read
  again on purpose send `after` with `wait=0`: the answer's `repeated` counts
  what the session already had. REST `GET /events` is unchanged.
