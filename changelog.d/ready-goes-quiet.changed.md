- **Old work nobody touched is no longer offered as ready.** An issue with nothing
  recorded on it, or on an issue that blocks it, for 14 days is held back from
  `claim_next_ready`, the desk's ready lane and `is:ready`, and listed as
  `gone_quiet`; the new `is:quiet` query lists them all. On a measured instance 41 of the 44 issues offered to one agent were
  finished or no longer wanted, and only 1 of 1,165 claims had taken an issue that
  old. Any act on the issue offers it again and a direct claim still works.
  `ATHENA_READY_QUIET_DAYS` sets the days; `0` turns it off.
