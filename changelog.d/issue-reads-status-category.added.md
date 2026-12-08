- **Every read of an issue says what its status counts as.** `GET /issues`,
  `GET /issues/{ref}` and `GET /issues/{id}/children` (MCP `search_work`,
  `get_issue`, `list_subtasks`) carry `status_category`: `todo`, `doing` or
  `done`. A project names its own statuses, so `status` alone did not say
  whether an issue called "shipped" was finished. The rows were always built
  with it; the read model did not name the field. It costs 25 bytes a row. An
  issue's ETag is unchanged, and the answer to a write does not carry it.
