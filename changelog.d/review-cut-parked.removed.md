- **The five parked subsystems are removed.** Automation rules, outbound
  webhooks, the graph view with its mention finder, saved filters, and the
  sprint pages with the project timeline were parked and answered 410. Their
  routes (57), MCP tools (18), pages and background loops are now gone, with
  the parking that held them. A removed route answers 404 like any unknown
  route, and a removed MCP tool answers `retired` with what to use instead.

  Nothing was deleted from a database. The tables of the five and every row in
  them are still there, and nothing reads or writes them. An issue still
  carries its sprint: `sprint_id` on an edit, the placement form, the list
  and board filters, and the `sprint:` query term work as before, but nothing
  in Athena makes, starts or completes a sprint any more.
