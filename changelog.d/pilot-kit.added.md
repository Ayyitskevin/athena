- The pilot kit. `docs/plans/PILOT.md` is a one-page plan for two to three
  weeks of real work: what to set up, what to do each day, and how its
  evidence decides what is pruned. `scripts/prune_evidence.py --log` reads
  athena-serve's request log beside the database: every tool called (how
  often, how often refused, by how many accounts), each profile's tools
  nobody called, and whether anything asked for a parked subsystem. The
  dashboard gains a **To check** panel: finished work waiting for your
  check, with what CI said and whether its agent closed it, which only the
  desk (REST and MCP) showed before.
