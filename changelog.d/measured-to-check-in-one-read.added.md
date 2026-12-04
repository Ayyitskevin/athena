- **The operator checks finished work in one read (M6).** Each To check row
  (`work.to_check` on the desk, and the dashboard's To check panel) now
  carries what the check reads: `report`, the completion report as its
  completer wrote it (results with their states, evidence, verdict,
  findings, unfinished and uncertainty, each object with `authored_by`);
  `issue.success_criteria`, the text under the issue body's success
  criteria heading; and `ci_commits`, every commit a forge source reported
  CI for, newest first, each with its checks combined and counted by state.
  In the measured run the operator read each finished issue with
  `get_issue` and `list_issue_comments` before its "Checked" comment, about
  three calls an issue, because the row named only the issue, who completed
  it and when. A row whose report is whole now makes the desk's move
  `comment_on_issue`; the rows share 8,000 characters of detail equally, and
  one over its share is cut, says `clipped` and names
  `get_issue_work_context`. A row reads only what it already showed its
  reader: its own completion event, and its issue's body and CI results.
