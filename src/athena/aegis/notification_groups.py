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

import json
import sqlite3

from athena.aegis import issue_activity, lease_commands, notification_state
from athena.core import authorship, notification_commands, notifications

#: How many rows one grouped read scans: the row inbox's own largest page.
SCAN_ROWS = 200

#: How much of an event's detail the desk's compact newest event shows: about
#: this many characters, cut at a word. A completion's detail is its whole
#: report (up to 8,000 characters of JSON); with five unread completions the
#: operator's desk reached 38 KB of notification groups, and the budget's
#: structural cut dropped a To check row, which carries each report itself.
DETAIL_CHARS = 200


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
    rows = notification_state.with_comments(conn, rows)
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
    and goes with it when there is none. A comment's event keeps its words on
    the issue, not in the trail: its notice carries them as ``said``
    (``notification_state.with_comments``), the first 200 characters, with
    ``clipped`` and the ``get_issue_comment`` call when there are more.

    A detail longer than :data:`DETAIL_CHARS` is cut at a word; a completion's
    (its lease generation and its whole report as JSON) is said in one line,
    its verdict and where the report is. Either way ``clipped`` is true and
    ``next`` is the call that reads the event whole: ``wait_for_events`` from
    just before it, on its target, one event, without waiting.
    ``GET /notifications/grouped`` and ``list_notifications`` keep the whole
    row."""
    event = {"verb": row["verb"], "by": row["actor_name"], "at": row["event_at"]}
    detail = row.get("detail")
    said = row.get("comment")
    if not detail and said:
        # A comment's notice: what was said (D97), and the call that reads
        # the comment whole when this is its start.
        event["said"] = said["excerpt"]
        if said["body_chars"] > len(said["excerpt"]):
            event["clipped"] = True
            event["next"] = {
                "tool": "get_issue_comment",
                "arguments": {
                    "issue_id": int(row["target_id"]),
                    "comment_id": said["id"],
                },
            }
        event[authorship.KEY] = row.get(authorship.KEY)
        return event
    if not detail:
        return event
    shown = (
        _completion_line(detail)
        if row["verb"] == "claim_completed"
        else _excerpt(detail, DETAIL_CHARS)
    )
    event["detail"] = shown
    if shown != detail:
        event["clipped"] = True
        event["next"] = {
            "tool": "wait_for_events",
            "arguments": {
                "kind": row["target_kind"],
                "target": int(row["target_id"]),
                "after": int(row["event_id"]) - 1,
                "limit": 1,
                "wait": 0,
            },
        }
    event[authorship.KEY] = row.get(authorship.KEY)
    return event


def _excerpt(text: str, limit: int) -> str:
    """``text`` whole when it fits, else its first ``limit`` characters cut
    back to the last space in their second half (at ``limit`` failing that)."""
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit + 1)
    return text[: cut if cut >= limit // 2 else limit].rstrip()


def _completion_line(detail: str) -> str:
    """A completion's detail in one line: the reporter's verdict, when it gave
    one of the closed set, and that the report is on the issue. The detail is
    ``generation <tag>`` and, when a report was given, the report as JSON; the
    lease generation is no business of the reader's and the JSON is the To
    check lane's and the work context's to show."""
    _head, marker, payload = detail.partition(issue_activity.COMPLETION_REPORT_MARKER)
    if not marker:
        return "completed without a report"
    try:
        verdict = json.loads(payload).get("verdict")
    except (ValueError, AttributeError, RecursionError):
        verdict = None
    if verdict in lease_commands.COMPLETION_VERDICTS:
        return f"completed, verdict {verdict}; the report is on the issue"
    return "completed with a report; the report is on the issue"
