- **Beside an issue, `_etag` in an MCP answer is the issue's.**
  `get_issue_work_context` no longer answers with the packet's own `_etag`,
  which no tool takes and which an agent passed to `claim_issue` (412). With
  `explain=true` the packet carries it as `work_context_etag`. Use
  `issue_etag`, as before. REST is unchanged.
