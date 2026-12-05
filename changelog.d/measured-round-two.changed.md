- **Measured, round two: what the first build's acceptance runs still showed
  (D95 to D97).** The same harness, run against the built M1 to M10, met M1
  and missed most of the turn targets; reading the transcripts gave four
  causes, each changed here.
  - **A claim's work carries the project's rules, once a session (D95).**
    Once a claim answered with the brief work context, seats stopped reading
    the full one, the only place the project's conventions page reached them,
    and commits stopped following it. Over MCP the brief packet now carries
    `project`, whole until the session has been sent it and one `unchanged`
    stub after; the read and the claims share that memory. REST's
    `?brief=true` is unchanged; `?brief=true&rules=true` is the new read.
  - **A To check row is the whole check.** Each row carries `issue.body`
    (what the issue asked, where the first build carried only its success
    criteria), `note` (the newest comment its completer wrote) and
    `more_comments` (how many other comments on it you did not write),
    beside `report` and `ci_commits`. A row that
    is not `clipped` makes the desk's move `comment_on_issue`; a body that
    must be cut gives way to `issue.success_criteria`. The dashboard's To
    check panel shows the note.
  - **An answered question leads to the claim.** The desk's move for your own
    answered question is `claim_issue` with the tag the ready lane shows,
    where it named a work-context read the claim then repeated.
  - **Short bodies arrive whole in the ready lane (D96).** A lane's openings
    share 3,000 characters, 1,000 at most each and never less than 300, where
    each was cut at 300; the session-start text may take 6,000 characters.
  - **A comment's notice says what was said, and an idle session is told it
    is idle (D97).** A group's newest notice of a comment carries the comment
    (`comment` on the row, `said` in the desk's compact preview), and so does
    every comment's row in the row inbox (`GET /notifications`). A question
    asked of you that is marked `answered` carries the newest reply
    (`replies`, `replies_total`). For a desk
    that asks nothing, the session-start hook says so, says what each unread
    notice is, names the one `mark_notification_read` call that marks them
    read, and says that the session can end.
