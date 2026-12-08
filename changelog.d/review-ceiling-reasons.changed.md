- **The reasons a measured ceiling moved are kept in a file that can be
  read.** The three ceiling files for a scripted agent's day held every
  change's reason inside one JSON string each, 50 KB between them, so a new
  reason appeared in a diff as one 23 KB line. The 110 reasons are now in
  `tests/CEILINGS.md`, word for word and one entry a change, and each file's
  note says only what it measures and where a new reason goes.
