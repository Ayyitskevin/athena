- **An MCP config that names no profile gets the one its token earns, not
  every tool.** An admin token gets `operator`, a token with `docs:write`
  `seat+knowledge`, and any other `seat`, as onboarding would print. Name
  `ATHENA_MCP_PROFILE=full` for every tool. A session whose scopes Athena could
  not report at startup keeps every tool, as before. Printed configs already
  name a profile and are unchanged.
