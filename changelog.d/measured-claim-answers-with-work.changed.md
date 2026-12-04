- **A claim answers with the work.** Over MCP, a successful `claim_next_ready`,
  and a `claim_issue` that acquires a lease (not a renewal), answer with the
  claimed issue's brief work context as `work`: the very object
  `get_issue_work_context(issue_id=..., brief=true)` answers, with the body, the
  issue ETag, dependencies, warnings, work order and the generation the seat now
  holds. In the measured runs 14 of 29 `get_issue` reads came straight after a
  claim that answered with the lease alone; in the agent's-day test the seat's
  day went from 18 calls to 16. `athena-mcp` reads it after the claim, so the
  REST claim answers are unchanged (D90); a replayed receipt reads none, and a
  work read that fails is said in `work` with the call that makes it, never
  raised over the lease the seat now holds. Over the tool's budget the work
  gives up its dependency rows first and its description last, each cut naming
  the call that reads it on.
