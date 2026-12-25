# Quiet work is not ready

Date: 2026-12-24, the date it was proposed.
Status: Proposed. The owner asked for improvements built from failures observed on
a live instance; the owner has not ruled on this rule or on its 14 days.
Superseded-by: None.

## Context

The ready rule offered an agent 44 issues, of which 3 were real work. Nothing
recorded on an issue told the finished ones apart, but only 1 of 1,165 claims
had taken an issue idle for 14 days or more. The measurements are in the
[specification](../plans/READY_QUIET_SPEC.md).

## Decision

An issue is ready only if something was recorded on it, or on an issue that
blocks it, in the last `ATHENA_READY_QUIET_DAYS` days (14; `0` turns the rule
off). Any act by any account counts, handing it out included. An imported event
counts from when it arrived.

Quiet work is listed on the desk as `gone_quiet` and counted in an empty pickup.
Nothing is closed, archived or relabelled, and direct `claim_issue` is unchanged.

## Consequences

The ready predicate of [atomic pickup](2026-11-17-atomic-ready-pickup.md) gains a
condition; the [awaiting-answer rule](2026-11-22-ready-rule-awaiting-decision.md)
stands and takes precedence in the reason a row gives.

A backlog filed far ahead is held back after two weeks and costs one comment per
issue to offer again. An operator who works that way sets the days higher, or 0.

An account can offer its own quiet issue again by commenting. That is intended:
the comment is the statement that somebody looked.

## Sources

- The owner's request of 2026-12-24, which asked for a specification from
  evidence and for it to be built. It did not name this rule.
- [Specification and measurements](../plans/READY_QUIET_SPEC.md); implementation
  in `src/athena/aegis/ready_queue.py`; tests in `tests/test_ready_goes_quiet.py`.
