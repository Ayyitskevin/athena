- **A completion that leaves the issue open says who looks at it next.**
  `complete_claim` without `close_status` answers with `to_check_by`, the
  accounts whose desk names the issue now, and its `next.hint` says so; an
  empty list means nobody else answers for it. A ready issue you completed
  and another account answered carries `back_to_you` (`{by, at, how}`).
