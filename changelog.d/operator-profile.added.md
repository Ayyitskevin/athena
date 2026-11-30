- **An `operator` profile for the operator's own MCP session.** It is the
  conductor's set plus the 31 tools an operator drives a fleet with:
  approvals, run controls, pausing, budgets and onboarding of agents, fleet and
  run-health reads, run history and undo, and bulk changes to issues. It needs an
  admin token, and agent onboarding never prints it. An admin session listed
  every tool (about 120,000 bytes) to get these; `operator` lists 77,875.
