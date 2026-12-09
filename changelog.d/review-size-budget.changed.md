- **The runtime has a size budget.** Every addition to Athena's surface had to
  say what it earned, and every addition did; nothing limited the total. The
  surface check now also holds the lines of Python code under `src/athena`
  to `[budget]` in `scripts/surface_counts.toml`, set at today's 74,844.
  Comments, docstrings and blank lines are not counted. A change that would
  pass the budget removes as much as it adds, a cut leaves the room it made,
  and raising the number is the owner's decision.
