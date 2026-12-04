"""The desk previews each notification group's newest event compactly (M5).

WHY: in the measured runs (docs/plans/MEASURED_SPEC.md, F3) a seat's desk was
3.9 KB, and half of it was notification groups, each repeating a whole event
envelope: the notification's id, the event's id, two timestamps, the actor's
id, and the target the group already names. About 350 bytes a group, read on
every ``my_desk``. The desk's grouped preview (``GET /desk?group=issue``, the
MCP desk's default) now carries the newest event as what happened, who did it,
when, and the detail text with that text's author; the group keeps its target
and the ``unread_ids`` that acknowledge it. ``GET /notifications/grouped`` and
``list_notifications``, where a reader goes for the rows, keep the whole row.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
import pytest
from support import ADMIN, add_user, as_user, bootstrap, make_app

from athena.aegis import notification_groups

OWNER = as_user(2)

#: What the compact newest event holds: always what, who and when; the detail
#: and its author when the event has a detail.
BARE_KEYS = {"verb", "by", "at"}
COMPACT_KEYS = BARE_KEYS | {"detail", "authored_by"}
#: The envelope's own keys, which the group around it already says or which
#: name rows the reader never acts on.
ENVELOPE_KEYS = {
    "id",
    "event_id",
    "created_at",
    "actor_id",
    "actor_name",
    "target_kind",
    "target_id",
    "event_at",
    "read_at",
    "target_state",
}


def _size(value: Any) -> int:
    return len(json.dumps(value, separators=(",", ":")).encode("utf-8"))


@pytest.fixture
def inbox(tmp_path) -> Any:
    """The owner of two issues; the admin comments three times on one, and
    comments on the other and then starts it, so the owner's inbox holds two
    groups: one whose newest event is a comment (its words stay on the issue:
    the event's detail is empty) and one whose newest is a status change (its
    detail says from what to what)."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        owner = add_user(client, "owner@e.com", name="Owner")
        issues = []
        for title in ("busy", "quiet"):
            created = client.post(
                "/issues",
                json={"title": title, "assignee_id": owner["id"]},
                headers=ADMIN,
            )
            assert created.status_code == 201, created.text
            issues.append(created.json()["id"])
        busy, quiet = issues
        for target, times in ((busy, 3), (quiet, 1)):
            for n in range(times):
                said = client.post(
                    f"/issues/{target}/comments",
                    json={"body": f"the admin's note {n} on #{target}"},
                    headers=ADMIN,
                )
                assert said.status_code == 201, said.text
        started = client.patch(
            f"/issues/{quiet}", json={"status": "in_progress"}, headers=ADMIN
        )
        assert started.status_code == 200, started.text
        yield {"client": client, "busy": busy, "quiet": quiet}


def _desk_groups(client: TestClient) -> list[dict]:
    desk = client.get("/desk", params={"group": "issue"}, headers=OWNER)
    assert desk.status_code == 200, desk.text
    return desk.json()["signals"]["notifications"]


def _inbox_groups(client: TestClient) -> list[dict]:
    grouped = client.get(
        "/notifications/grouped", params={"unread": True}, headers=OWNER
    )
    assert grouped.status_code == 200, grouped.text
    return grouped.json()["items"]


def test_the_desk_carries_the_newest_event_as_verb_by_at_and_detail(inbox):
    client = inbox["client"]
    desk, rows = _desk_groups(client), _inbox_groups(client)

    assert [group["target_id"] for group in desk] == [
        group["target_id"] for group in rows
    ]
    shapes = set()
    for compact, whole in zip(desk, rows, strict=True):
        newest, row = compact["newest"], whole["newest"]
        expected = {"verb": row["verb"], "by": row["actor_name"], "at": row["event_at"]}
        if row["detail"]:
            # The detail is the actor's words: it keeps its author (A10).
            expected |= {"detail": row["detail"], "authored_by": row["authored_by"]}
        assert newest == expected
        shapes.add(frozenset(newest))
        # The group around it is the grouped inbox's group, ids and all.
        assert {key: value for key, value in compact.items() if key != "newest"} == {
            key: value for key, value in whole.items() if key != "newest"
        }
    # Both kinds are here: a status change says what changed and who said it;
    # a comment's event has no words to carry, nor an author for them.
    assert shapes == {frozenset(COMPACT_KEYS), frozenset(BARE_KEYS)}
    assert desk[0]["newest"]["verb"] == "changed_status"
    assert desk[1]["newest"] == {
        "verb": "commented",
        "by": "Ann",
        "at": rows[1]["newest"]["event_at"],
    }


def test_the_grouped_inbox_keeps_the_whole_row(inbox):
    """Where a reader goes for the rows, the row is whole: ids, target and
    both timestamps."""
    for group in _inbox_groups(inbox["client"]):
        assert ENVELOPE_KEYS - {"read_at"} <= set(group["newest"])


def test_a_compact_group_is_smaller_and_still_acknowledges_itself(inbox):
    client = inbox["client"]
    desk, rows = _desk_groups(client), _inbox_groups(client)
    for compact, whole in zip(desk, rows, strict=True):
        # The ids, the repeated target and the second timestamp are gone.
        assert _size(whole) - _size(compact) >= 100, (whole, compact)

    busy = next(group for group in desk if group["target_id"] == inbox["busy"])
    acked = client.post(
        "/notifications/read_all", json={"ids": busy["unread_ids"]}, headers=OWNER
    )
    assert acked.status_code == 200, acked.text
    assert acked.json() == {"count": len(busy["unread_ids"]), "not_found": []}
    assert [group["target_id"] for group in _desk_groups(client)] == [inbox["quiet"]]


def test_an_event_without_detail_is_compact_without_an_author():
    """No detail, no peer text: the author goes with the detail."""
    row = {
        "id": 9,
        "event_id": 40,
        "created_at": "2026-12-04T10:00:00Z",
        "actor_id": 3,
        "actor_name": "Terra",
        "verb": "claimed",
        "target_kind": "issue",
        "target_id": 7,
        "detail": None,
        "event_at": "2026-12-04T10:00:00Z",
        "authored_by": {"id": 3, "is_agent": True},
    }
    assert notification_groups.compact_event(row) == {
        "verb": "claimed",
        "by": "Terra",
        "at": "2026-12-04T10:00:00Z",
    }
    (group,) = notification_groups.group_rows([row], compact=True)
    assert group["newest"] == notification_groups.compact_event(row)
    assert group["unread_ids"] == [9]
    (whole,) = notification_groups.group_rows([row])
    assert whole["newest"] is row
    # An empty detail (a comment's event) is no text either.
    assert notification_groups.compact_event({**row, "detail": ""}) == (
        notification_groups.compact_event(row)
    )
