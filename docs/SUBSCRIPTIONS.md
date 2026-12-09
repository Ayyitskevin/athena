# Subscriptions — watching, and the space that says when it moved

A **watch** subscribes your inbox to something. When an event lands on a target
you watch, you get a notification pointing at the activity row that caused it —
the inbox renders from the same event the feed does, so a notification is a
pointer, never a copy.

```text
POST   /watches                        {"target_kind": "space", "target_id": 4}
DELETE /watches/{target_kind}/{target_id}
GET    /notifications?unread=true
GET    /notifications/priority?digest=true
GET    /watches/{target_kind}/{target_id}/preference
PUT    /watches/{target_kind}/{target_id}/preference
DELETE /watches/{target_kind}/{target_id}/preference
```

MCP: `watch(target_kind, target_id)` · `unwatch(target_kind, target_id)` ·
`list_notifications(unread=…)` · `mark_notification_read(…)`. Priorities,
mutes and digests are a person's inbox setting, over REST and in the browser:
their tools are retired. The Desk reports the unread count, so an agent that
calls `my_desk()` already sees the signal without a second read (see
[`DESK.md`](DESK.md)).

Three kinds are watchable: `issue`, `page`, `space`.

## Why a space is watchable

A space used as a fleet's shared memory is only useful if the fleet hears it
move. Watching every page individually does not survive a space that grows;
polling the whole tree is the thing subscriptions exist to avoid. So a watch on
a space subscribes you to:

- the **space's own** lifecycle — created, edited, deleted, members added or
  removed; and
- **every event on every page inside it** — created, edited, archived, restored,
  labelled, moved, commented, deleted.

One rule, no carve-outs: an event reaches you if its target *is* the thing you
watch, or is a page *inside* a space you watch. Comments count, because "the
handbook changed" includes the argument about it.

## What it costs, and the read-time volume controls

A space subscription is deliberately loud. A busy space will fill an inbox.
Per-watch preferences can override priority, mute the watch until an explicit
UTC timestamp, or assign a digest window. These are **read-time projections**:
they annotate or filter the existing inbox rows and never create a second event
store, background delivery, email, push, daily rollup, or alerting daemon. A
digest bucket says which recorded events belong together; it does not claim that
anything was sent.

Preferences are reversible personal state. They require an active watch, record
no activity event, and are deleted when the watch is removed, so an old mute
cannot silently reactivate after a later re-watch. Unknown/corrupt priority or
window values fail conservatively: the row remains visible and is marked invalid
rather than falling below a filter. `unwatch` remains the way to stop future
inbox fan-out entirely.

For a page event delivered through a space watch, that space's preference shapes
the row. If the same actor has preferences for both the page and its containing
space, the direct page preference wins. Deleting a page removes the evidence of
which space contained it; retained history then ignores any surviving space
preference and remains visible with the default projection rather than guessing
and risking suppression.

The fan-out itself is bounded by watcher count and costs one indexed lookup per
page event. It lives in exactly one place — `notifications.notify_watchers`,
which `activity.record` calls once — so there is no second call site that can
drift out of agreement about who hears what.

## Duplicates, and your own actions

- Watching twice is a no-op: `(user, kind, id)` is the primary key.
- Watching a page **and** its space delivers **one** notification per event, not
  two: `UNIQUE (user_id, event_id)` collapses the two passes.
- Your own action never notifies you, on either path. An agent subscribed to its
  own working space does not wake itself up on every write it makes.

Two events reach inboxes by rule rather than by watch. When the last open
child of an issue closes, the issue gets one `children_done` event, delivered
to its creator and assignee only (not to whoever closed that child); it closes
nothing. It is recorded only when every child is readable by anyone who can
read the issue (in its project, the backlog or a public project): everyone who
can read the issue reads the event, so its moment and its count must not
depend on hidden work. A hierarchy that reaches into another private project
gets no `children_done`; the desk's `work.sub_issues_done` lane still lists it
for its owner, weighed by the sub-issues they can see. And `approval_consumed` reaches no inbox at all: it is bookkeeping for
an act that has its own event.

An agent account's act on an issue reads its notices about it (D93,
docs/plans/archive/MEASURED_SPEC.md M4): its claim, comment, yield or completion on the
issue marks its own unread notifications whose event is on that issue read, in
the act's transaction, so REST and MCP agree. Only rows it can still see are
touched, nothing that arrives after the act, and never another account's. A
lease renewal is not such an act, and a person's inbox is left alone: the
operator reads theirs on a page. In the measured runs seats spent 0.63 calls per
landed issue listing and acknowledging notices about work they already held.

`GET /notifications/grouped` reads the same inbox one row per target: how many
rows it holds and how many are unread, its verbs, the newest row in full, and
`unread_ids`, which `POST /notifications/read_all` takes as `ids` to acknowledge
that group and nothing else. It scans the newest 200 rows; `complete` says
whether that was the whole inbox. When it was not, `has_more` is true and
`next_cursor`, sent back as `cursor` (D2), groups the next 200 rows below the
oldest one scanned: a target may appear again there, counted from those rows.
`list_notifications` names that cursor as its `next`, where it used to answer
`truncated` with no way on once an inbox passed 200 rows (measured
specification M9). `GET /notifications` lists rows as before, each comment's
notice with its `comment` (below). The desk's grouped
preview (`GET /desk?group=issue`, the MCP desk's default) is the same groups
with each newest row compact: `verb`, `by`, `at`, and `detail` with its
`authored_by` when the event has a detail (M5), since the group already names
the target. A comment's event has none (its words stay on the issue), so a
group's newest row, when it is a comment's notice, carries what was said
(D97): `comment` (`id`, `excerpt`, the first 200 characters, and
`body_chars`) on the whole row, and `said` in the compact one, with `clipped`
and the `get_issue_comment` call when the comment is longer. A seat with
nothing left to do read each such thread to learn that every comment was a
sign-off. A
detail over 200 characters is cut at a word, and a completion's is one line
(its verdict, and that the report is on the issue), each with `clipped: true`
and the `wait_for_events` call that reads the event whole.

## Visibility

Notifications are written **ungated** and the inbox filters at **read** time. A
space can go private after you subscribed, and the honest response is for the
already-recorded rows to stop rendering — not for a write path to have quietly
decided your future visibility. So:

- a watcher who cannot see the space sees nothing from it in their inbox, and it
  does not count toward their unread badge;
- the web watch buttons refuse a space you cannot see with the same 404 a missing
  space gets — "private" and "missing" must be indistinguishable, or the button
  becomes an existence oracle;
- the REST boundary does **not** check the target exists. Watching id 9999 is
  allowed and delivers nothing, exactly as for issues and pages. A subscription
  is a statement about your inbox, not an assertion that the target is real.

## Deletion: the event is delivered, and who can read it

Deleting a page now **records the event before the purge**, inside the same
transaction, so the notification reaches the page's watchers and its space's
watchers before their route to it disappears. It used to be the other way:
`purge_page` dropped the page row and its watches, and only then was
`page_deleted` recorded, so both routes to a watcher were already gone by the
time the event existed. Nobody was notified at all — not even an admin.

**What renders is another question, and the honest answer is a limit.** The
inbox proves a page event's visibility by looking the page up. Once the row is
gone there is nothing left to prove it with, so the gate fails **closed**:

| Reader | Sees `page_deleted` in the inbox |
|---|---|
| Admin (ungated read) | yes |
| Anyone else | no — it is filtered, and does not count as unread |

So an operator supervising a fleet learns a shared page was deleted; a
non-admin subscriber learns it by the page's absence, not by an inbox row. The
same is true of *every* earlier notification about that page: they stop
rendering when it goes.

Making the deletion legible to non-admins needs an event-time visibility
envelope for page targets — the thing issue events already carry, and pages do
not. That is an access-model change, and it is recorded here as a limit rather
than smuggled in behind a subscription feature.

Notifications themselves survive the target, deliberately. They point at the
append-only activity trail, which outlives the page, so nothing dangles.

## What a subscription is not

- It is **not** a permission. Watching grants nothing; the inbox gates on the
  visibility you already had.
- It is **not** delivery. Athena has no email, no push, no webhook fan-out per
  watcher. A notification waits in an inbox until something reads it; priority,
  mute, and digest views do not change that fact.
- It is **not** a claim that you saw anything. Unread state is a read receipt you
  set, not an observation Athena makes about you.
