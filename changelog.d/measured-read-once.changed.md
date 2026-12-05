- **A project page is sent once a session.** Over MCP, a page in a work
  context's `project.pages.items` that this `athena-mcp` process already sent
  whole, and that has not changed since, comes back as a stub: `{kind, id,
  title, authored_by, unchanged: true, next}`, whose `next` is the same
  `get_issue_work_context` with the new optional `repeat=true` and whose hint
  says the page was sent earlier in the session. A changed page is sent whole
  again, and a page shorter than its stub is always sent whole. The memory is
  the process's, never the server's (D92): a new session, a restart, REST and
  `explain=true` get every page whole, and a page the packet or the budget cut
  is never a stub. In the measured runs the project's conventions page was about
  a quarter of each 6.6 KB work-context read; in the test's project a second
  read is 3,091 bytes where the first was 4,602.
