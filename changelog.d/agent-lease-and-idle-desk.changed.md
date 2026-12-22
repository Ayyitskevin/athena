- **An empty queue says when there is work nobody was given.** The idle desk and
  `claim_next_ready`'s `nothing_ready` answer (`unassigned_total`) count the open
  issues the agent can see that have no assignee, delegate or live lease. The
  agent still cannot claim them: the operator hands them out.
