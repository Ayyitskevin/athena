- **The operations guide is three guides.** `docs/OPERATIONS.md` had grown to
  19,000 words. Keeping the instance's data and getting it back is now
  `docs/BACKUP_AND_RESTORE.md` (storage integrity, growth and retention, the
  recovery bundle, restore, the three exports), and what a script or agent
  calling REST directly needs is `docs/API_CALLERS.md` (delegation pickup,
  claiming and yielding, retry keys, guarded issue edits). The runbook keeps
  running the instance and is 12,600 words. No text was rewritten: sections
  moved whole, with every link and anchor re-pointed. `athena-doctor` and the
  startup refusals that name the restore runbook now name the new file.
