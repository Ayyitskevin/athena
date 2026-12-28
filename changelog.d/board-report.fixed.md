- **`scripts/prune_evidence.py` reads what a running server wrote last.** It opened
  the database in a mode that ignores SQLite's write-ahead log, so a report run while
  the server had a connection open could leave out its newest work and not say so.
