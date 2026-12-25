# Pickup offers an agent its own work

Date: 2026-12-24.
Status: Proposed. Built on the owner's request for improvements from observed
failures; the owner has not ruled on this rule.
Superseded-by: None.

## Context

The ready rule offered what an account may claim, and an administrator may claim
anything. An agent with that role was offered 44 issues, 34 of them assigned to
somebody else or to nobody. A first answer the same day, holding back work untouched
for 14 days (#547), was withdrawn before release: age did not tell finished work
from real work.

## Decision

An agent is offered only what is assigned or delegated to it, an administrator
included. A direct `claim_issue` keeps the administrator's reach, and a person who
is an administrator still sees everything claimable. The attention card counts open
issues with no recorded work in 14 days and links to them.

Nothing is closed, hidden or relabelled by age.

## Consequences

The ready predicate of [atomic pickup](2026-11-17-atomic-ready-pickup.md) is narrower
for one kind of account; the
[awaiting-answer rule](2026-11-22-ready-rule-awaiting-decision.md) stands.
Work given to nobody waits for the operator to assign it, and an empty pickup counts
it.

## Sources

- The owner's request of 2026-12-24. It did not name this rule.
- [Specification, measurements and the review](../plans/PICKUP_SCOPE_SPEC.md);
  implementation in `src/athena/aegis/ready_queue.py` and
  `src/athena/aegis/work_progress.py`; tests in
  `tests/test_pickup_offers_own_work.py`.
