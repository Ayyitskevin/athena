- **The five parked subsystems are removed.** Automation rules, outbound
  webhooks, the graph view with its mention finder, saved filters, and the
  sprint pages with the project timeline were parked and answered 410. Their
  routes (57), MCP tools (18), pages and background loops are now gone, with
  the parking that held them. A removed route answers 404 like any unknown
  route, and a removed MCP tool answers `retired` with what to use instead.

  Nothing was deleted from a database. The tables of the five and every row in
  them are still there, and nothing reads or writes them. An issue's own
  sprint went in a later change of the same release.
