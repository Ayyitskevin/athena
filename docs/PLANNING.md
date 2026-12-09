# Planning: live rollups

How far along a piece of work is, read from the work itself. A parent issue
shows where its sub-issues stand, and a page can carry the same figure.

The timeline and the sprint pages that this document also described were cut on
2026-12-09 with the rest of the sprint lifecycle, and the same day an issue
stopped having a sprint ([OPERATIONS.md](OPERATIONS.md#removed-subsystems)).

- [Live rollups](#live-rollups)
- [The rollup embed](#the-rollup-embed)
- [Limits, stated](#limits-stated)

## Live rollups

A parent issue's page shows how its sub-issues are distributed across status
categories, as a bar and a sentence: *50% done — 1 done, 0 in progress, 1 to
do*. It is computed on **every read** from the real children. There is no
denormalized progress column and there must not be: a cached rollup is stale
the moment a child moves, and it is a visibility leak the moment a different
viewer opens the page.

**Done-ness is a category, never a status name.** The buckets come from each
child's own project status configuration, so a project whose finished state is
called `shipped` fills the bar exactly like one that calls it `done` — the
promise [QUERY.md](QUERY.md) and [WORKFLOW_GATES.md](WORKFLOW_GATES.md) already
make about closed-ness. A child in a *different* project resolves against that
project's vocabulary, because parenting has no same-project rule.

Two exclusions, both deliberate:

| Excluded | Counted aloud? | Why |
|---|---|---|
| Archived children | **Yes** — "1 archived child is not counted" | Abandoned work must not sit in a denominator forever, but a bar that quietly drops rows is a lie |
| Children the viewer cannot see | **No** | Reporting them would make the bar an existence oracle for private work |

A parent with no live children reports 0%, not 100%: having nothing to do is
not the same as being finished. For the same reason **100% is reserved for
everything being done and 0% for nothing being done** — 199 of 200 children
rounds to 99%, not to a triumphant 100. And a parent whose children are *all*
archived says exactly that, rather than reporting 0% as though the work were
untouched.

## The rollup embed

The same computation is available inside a page, so a plan document can carry
live progress instead of a number somebody pasted in last month:

````text
```athena
kind: rollup
issue: ATH-12
title: Migration progress
```
````

`issue:` takes an id or a project key, exactly like `kind: issue`. The embed
resolves per request against **the reader**, so two people can open the same
page and correctly see different totals when one of them cannot see a child.

It is the same `aegis/rollups.py` call the issue page makes. That is the point:
one owner for the number means the page and the dashboard-in-a-page cannot
disagree about how done something is. See [EMBEDS.md](EMBEDS.md) for the
directive syntax, budgets, and how a refused embed renders.

## Limits, stated

- The rollup counts **direct children only**, one level deep. A grandchild's
  progress does not roll up into its grandparent.
- Archived children and children the viewer cannot see are not counted (see the
  table above for which of the two is said aloud).

## What a rollup does not claim

It does not schedule, assign, reorder or predict. It reports how many children
are in each status category right now. There is no critical path, no forecast
completion date, no velocity and no target date: Athena schedules nothing and
chases nobody.
