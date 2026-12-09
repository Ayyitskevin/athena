- **An answer's `next` names only tools the session carries.** Athena writes
  each `next` for a seat. A session whose profile or token scopes leave that
  tool out was still pointed at it, and the call was refused as not in the
  session. Over MCP such a `next` is now null, and a list of them (the desk's)
  loses the entry. An operator's desk no longer says to claim the next issue.
