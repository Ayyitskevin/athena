- **22 MCP tools are retired (operator specification O3.2):** the ones that
  duplicated another, and the ones no agent profile reached. `full` lists 108
  tools on a default install, not 148. Seven names with one replacement are
  answered as it where the session carries it: `list_issues` as
  `search_work`, `recent_events` as `wait_for_events` with `wait=0`,
  `whoami` and `my_office` as `my_desk`, `search_workspace` as `search`,
  `set_issue_sprint` as `set_issue_placement`, and
  `list_priority_notifications` as `list_notifications`. Any other call of a
  retired name answers code `retired` with what to use. The work-query and
  embed vocabularies are the MCP resources `athena://help/query` and
  `athena://help/embeds`. Every REST route stays.
