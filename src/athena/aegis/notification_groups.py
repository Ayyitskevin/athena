"""The inbox one row per target (AD12, D34).

In docs/plans/reports/agent-day-2026-11-26.md (DAY-10) one closed slice left
the conductor nine unread rows, most of them on one issue. Grouped, that is
one row: the target, how many rows it holds, the newest of them (in full here,
compactly in the desk's preview: M5), and the ids that acknowledge exactly that
group. Grouping is a read over the existing rows: nothing is stored, merged or
marked.

The read scans the newest ``SCAN_ROWS`` rows (the inbox's own maximum page),
then groups them in order of each target's newest row. ``complete`` says
whether the scan reached the end of the inbox; when it did not, older rows of a
listed target are not in its count, and a scan from ``before`` (the oldest id
this one scanned) groups the next ``SCAN_ROWS``. A target may then appear in
both: each scan counts the rows it read.
"""

from __future__ import annotations

import sqlite3

from athena.aegis import notification_state
from athena.core import authorship, notification_commands, notifications

#: How many rows one grouped read scans: the row inbox's own largest page.
SCAN_ROWS = 200


def grouped_inbox(
    conn: sqlite3.Connection,
    actor: dict,
    *,
    unread_only: bool,
    limit: int,
    before: int | None = None,
) -> dict:
    rows = notifications.list_notifications(
        conn,
        actor["id"],
        unread_only=unread_only,
        limit=SCAN_ROWS,
        actor=actor,
        before_id=before,
    )
    rows = notification_state.annotate_inbox(conn, actor["id"], rows)
    return {
        "items": group_rows(rows)[:limit],
        "complete": len(rows) < SCAN_ROWS,
        "rows_scanned": len(rows),
        "oldest_id_scanned": int(rows[-1]["id"]) if rows else None,
    }


def group_rows(rows: list[dict], *, compact: bool = False) -> list[dict]:
    """``rows`` (newest first) one per target, in order of each target's
    newest row: its count, unread, verbs, the newest row and the unread ids
    that acknowledge just that group. Also the desk's grouped preview, which
    passes ``compact`` to carry the newest row as :func:`compact_event` says;
    the grouped inbox carries it whole."""
    groups: dict[tuple[str, int], dict] = {}
    for row in rows:
        key = (row["target_kind"], int(row["target_id"]))
        group = groups.get(key)
        if group is None:
            group = groups[key] = {
                "target_kind": row["target_kind"],
                "target_id": int(row["target_id"]),
                "count": 0,
                "unread": 0,
                "verbs": [],
                "newest": compact_event(row) if compact else row,
                "unread_ids": [],
            }
        group["count"] += 1
        if row["verb"] not in group["verbs"]:
            group["verbs"].append(row["verb"])
        if row.get("read_at") is None:
            group["unread"] += 1
            if len(group["unread_ids"]) < notification_commands.MAX_ACKNOWLEDGE_IDS:
                group["unread_ids"].append(int(row["id"]))
    return list(groups.values())


def compact_event(row: dict) -> dict:
    """A group's newest row as the desk previews it (M5): what happened
    (``verb``), who did it (``by``, the actor's display name), when (``at``)
    and the event's ``detail`` text with that text's ``authored_by``.

    The group around it already names the target and holds the ids that
    acknowledge it, so the row's own ids, its repeated target and its second
    timestamp are left out: in the measured runs a seat's desk was 3.9 KB,
    half of it notification groups each repeating a whole event envelope.
    ``authored_by`` stays with the detail, which is the actor's words (A10),
    and goes with it when there is none: an empty detail (a comment's event
    keeps its words on the issue, not in the trail) is no text to attribute.
    ``GET /notifications/grouped`` and ``list_notifications`` keep the whole
    row."""
    event = {"verb": row["verb"], "by": row["actor_name"], "at": row["event_at"]}
    if row.get("detail"):
        event["detail"] = row["detail"]
        event[authorship.KEY] = row.get(authorship.KEY)
    return event
