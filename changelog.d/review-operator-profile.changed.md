- **The operator profile carries 40 tools, not 77.** An operator's MCP session
  read 78 KB of tool listing before its first call. In 29 measured runs the
  operator's sessions made 1,469 calls and used 17 of the 77 tools. The
  `operator` profile is now those 17, 19 levers for a bad day (decide an
  approval, pause, resume, revoke, undo, steer a run, hand work over, bring an
  agent on, set a budget, read security events, settle an unknown retry key)
  and four tools those point at; its listing is 39 KB. It is no longer the
  conductor's set plus more: an operator does not claim or complete work, so
  the seat's loop is not in it. Nothing was removed from Athena. An admin
  token that names no profile gets `operator` as before, so a session that
  used one of the 37 other tools (archiving, bulk update, approval policy,
  run replay, dispatch among them) now sets `ATHENA_MCP_PROFILE=full`.
