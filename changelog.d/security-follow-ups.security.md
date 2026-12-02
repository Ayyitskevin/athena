- **Follow-ups to the independent review's repair round.** SSO sign-in for a
  removed account that never used SSO answered 500 (its email is still its
  own, so provisioning collided with it), which also said the account exists;
  it is now refused like any removed account. An attachment id is never issued
  twice (migration 0101): deleting the newest attachment no longer lets the
  next upload take its id and appear wherever the deleted file was named. The
  priority inbox's `observed_at` reads the app's clock, not the system's. And a
  new test reads every agent GET route before and after changes made only to
  work hidden from the agent (hidden sub-issues, edits, links, mentions,
  private pages, an attachment) and requires every answer to be the same.
