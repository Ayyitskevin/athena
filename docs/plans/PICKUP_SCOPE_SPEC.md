# An agent is offered its own work

Status: Built, 2026-12-24, on the owner's request of that date to specify
improvements from failures observed on a live instance and to have several models
refine them. The owner has not ruled on it. It replaces #547, which was merged and
withdrawn the same day and never released.

It is worked before the pilot reports, at the owner's request. The instance
measured is the pilot's own evidence: 812 issues, 474 of them in December.

## The problem

On 2026-12-24 one model read the 104 open issues of that instance against their
repositories and sorted them: 68 finished, 25 no longer wanted, 11 real work. An
agent coming back to pick up work was offered 44 of them, 3 real. The first five
in order were all finished or not wanted.

**Why 44:** that agent has the administrator role. The role lets it claim any
issue directly, and the ready rule took "may claim" for "should be offered".
34 of the 44 were assigned to somebody else or to nobody. The other agents,
members all, were offered one issue or none.

**Why they were open at all:** 47 completed issues filed before December were never
closed. `close_status` fixed that: 1 of the 472 completed in December is open.

## The change

1. The ready rule offers an agent what is assigned or delegated to it, whatever its
   role. `claim_next_ready`, the desk's ready lane and `is:ready` share the rule.
   A direct `claim_issue` is unchanged, and so is what a person who is an
   administrator sees.
2. The attention card counts open issues with no recorded work in 14 days and links
   to the search that lists them. No page of the owner's named that pile.

No migration, table, route, tool, setting or query atom.

| Offered on that board | Before | After |
|---|---|---|
| The administrator agent | 44 (3 real) | 10 (2 real) |
| Every other agent, together | 2 (0 real) | 2 (0 real) |
| The owner's page says | nothing | 102 untouched |

## What it does not do

- Eight of the ten are still finished or not wanted. They are old stock: 2 of
  December's 474 issues are still open, and neither is offered to an agent by this
  rule. Closing them is the owner's to order, not a rule's to guess.
- An administrator agent that files work and gives it to nobody is no longer handed
  it. An empty pickup counts it as `unassigned_total`. Of that agent's 605 past
  claims, 18 were on such issues, and none on an issue assigned to someone else.
- Eight of the 11 real issues wait on an answer (rule 6): four after a question, for
  every account, and four for the agent that completed them. No pickup rule reaches
  them. The owner's page counts seven of the eight; the last was worked on that week.

## What was tried and withdrawn

#547 held back any issue nobody had touched for 14 days (`gone_quiet`, `is:quiet`,
`ATHENA_READY_QUIET_DAYS`). Three other sessions, of three models, reviewed it
separately on a copy of the same data, then read each other. All three ended at
the change above. What they found, each reproduced:

- **It treated the symptom.** The administrator role made 34 of the 44 rows.
- **Its proof was weak.** "1 of 1,165 claims took an issue idle for 14 days" counts
  claims on issues mostly too new to have been idle. The fair measure is that 104
  issues sat open and idle for 14 days and 1 was claimed later. That says old work
  is abandoned, not that it is finished.
- **Age does not tell finished work from real work.** Idle for 14 days: 102 of 104
  issues, 66% finished, where the whole board is 65% finished. 10 of the 11 real
  issues were among them.
- **It hid the 3 real issues the agent was offered**, and what it listed the agent
  did not see: 0 of its 43 quiet issues were in the 20 rows of its desk, and neither
  its next moves nor its session start text named them.

Also rejected: closing on silence, which other trackers do and their users complain
of; offering old work last, because the ten rows are all old; and giving
the operator's MCP profile the bulk update, because a bulk close is the easiest way
to lose the real issues.

## What would prove it wrong

- The untouched count does not fall in a month. Then naming the pile on the owner's
  page was not enough.
- An administrator agent sits idle while `unassigned_total` counts work it should
  have had. Then the work needs assigning at filing, or this rule is too narrow.

The limit of the evidence: one board, one owner, and labels by one reader, the
author of #547.
