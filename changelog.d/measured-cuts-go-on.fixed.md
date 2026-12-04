- **Every cut an agent meets on an old ledger names how to go on (M9).** A
  seat's `list_notifications` answered `truncated: true, next: null` once its
  inbox passed 200 rows; `GET /notifications/grouped` now pages in D2's
  vocabulary (`cursor` in, `next_cursor` and `has_more` out) and the tool's
  `next` names that cursor, and a scan with more groups than the page holds
  says so. `get_issue_history` kept a long issue's newest 33 to 36 items with no
  way back: `GET /issues/{id}/history` now pages by event with `cursor`, a page
  never splits one event's items, the tool's `_truncated.items.next` names the
  call that reads on, and a holder's consecutive lease renewals are one item
  ("lease renewed N times, last at T"; 23 of 36 items on a long issue were
  renewals). The work context's activity cut names `wait_for_events` with the
  `after` and `limit` that return exactly the events cut, where it read from the
  issue's first event. And `GET /events` without `after` (a fresh session's
  first `wait_for_events`) still starts at the first event, as documented, but
  says how far behind that is in `behind` (`events`, counted to 500, `capped`,
  `oldest_at`) and names `from_now`, the `after` that reads only what happens
  next, the newest event the caller may see. The specification named
  `before` for the narrative; the repository's paging convention (D2, A13)
  admits only an opaque `cursor`, which carries that event id.
