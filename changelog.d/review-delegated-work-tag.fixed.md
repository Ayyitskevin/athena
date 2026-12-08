- **Delegated work is listed with the tag a claim takes.** Each row of
  `GET /delegations/me` (MCP `list_my_delegated_work`) now carries
  `issue_etag`, so a delegated issue can be claimed without reading it first.
  The row was always built with it and the desk's delegation lane always sent
  it; this route's response model did not name the field, so it was dropped.
