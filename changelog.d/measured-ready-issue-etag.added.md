- **Each ready-lane item carries the tag a claim takes.** Every item of
  `my_desk`'s `work.ready` and of `GET /desk/ready` has `issue_etag`, the same
  value `get_issue` answers as `_etag`, so asking the operator about a queued
  issue is `claim_issue(issue_id, if_match=<issue_etag>)` and then
  `yield_claim` with the question, with no read in between (M1, D89). Only the
  items the lane already shows carry one. `claim_issue`'s description names
  the ready lane among the places the tag comes from.
