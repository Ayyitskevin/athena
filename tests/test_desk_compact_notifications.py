"""The desk previews each notification group's newest event compactly (M5).

WHY: in the measured runs (docs/plans/archive/MEASURED_SPEC.md, F3) a seat's desk was
3.9 KB, and half of it was notification groups, each repeating a whole event
envelope: the notification's id, the event's id, two timestamps, the actor's
id, and the target the group already names. About 350 bytes a group, read on
every ``my_desk``. The desk's grouped preview (``GET /desk?group=issue``, the
MCP desk's default) now carries the newest event as what happened, who did it,
when, and the detail text with that text's author; the group keeps its target
and the ``unread_ids`` that acknowledge it. ``GET /notifications/grouped`` and
``list_notifications``, where a reader goes for the rows, keep the whole row.

A comment's event keeps its words on the issue, so its notice said only that
someone commented. In the acceptance runs a seat with nothing left to do read
each such thread (four ``list_issue_comments`` calls a session, nine to eleven
Athena calls in all) to learn that every comment was the operator's "Checked".
A group's newest notice of a comment now says what was said (D97): ``said`` in
the desk's preview, ``comment`` on the whole row; and a desk with nothing
asked names the one call that marks what it showed read.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
import pytest
from support import (
    ADMIN,
    add_user,
    as_user,
    bootstrap,
    client_as,
    make_app,
    mcp_server_for,
    mcp_sessions,
    mint_token,
    onboard_agent,
    run_agents,
)

from athena.aegis import notification_groups
from athena.mcp import server as mcp_server

OWNER = as_user(2)

#: What the compact newest event holds: always what, who and when; the detail
#: and its author when the event has a detail; what was said and its author
#: when the event is a comment's.
BARE_KEYS = {"verb", "by", "at"}
COMPACT_KEYS = BARE_KEYS | {"detail", "authored_by"}
SAID_KEYS = BARE_KEYS | {"said", "authored_by"}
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
        elif row["verb"] == "commented":
            # A comment's words are on the issue: the notice carries them.
            expected |= {
                "said": row["comment"]["excerpt"],
                "authored_by": row["authored_by"],
            }
        assert newest == expected
        shapes.add(frozenset(newest))
        # The group around it is the grouped inbox's group, ids and all.
        assert {key: value for key, value in compact.items() if key != "newest"} == {
            key: value for key, value in whole.items() if key != "newest"
        }
    # Both kinds are here: a status change says what changed and who said it;
    # a comment's notice says what was said (the newest of the three), and
    # who said it.
    assert shapes == {frozenset(COMPACT_KEYS), frozenset(SAID_KEYS)}
    assert desk[0]["newest"]["verb"] == "changed_status"
    assert desk[1]["newest"] == {
        "verb": "commented",
        "by": "Ann",
        "at": rows[1]["newest"]["event_at"],
        "said": f"the admin's note 2 on #{inbox['busy']}",
        "authored_by": {"id": 1, "is_agent": False},
    }
    assert rows[1]["newest"]["comment"] == {
        "id": rows[1]["newest"]["comment"]["id"],
        "excerpt": f"the admin's note 2 on #{inbox['busy']}",
        "body_chars": len(f"the admin's note 2 on #{inbox['busy']}"),
        "authored_by": {"id": 1, "is_agent": False},
    }
    # The row inbox shows every row, so every comment's notice says what was
    # said: the three on the busy issue each carry their own comment.
    listed = client.get("/notifications", params={"unread": True}, headers=OWNER)
    said = [
        row["comment"]["excerpt"]
        for row in listed.json()
        if row["verb"] == "commented" and row["target_id"] == inbox["busy"]
    ]
    assert said == [f"the admin's note {n} on #{inbox['busy']}" for n in (2, 1, 0)]
    assert all(
        ("comment" in row) == (row["verb"] == "commented") for row in listed.json()
    )


def test_a_long_comment_is_said_from_its_start_and_names_the_call_for_the_rest(inbox):
    client = inbox["client"]
    long = "Checked: " + "all three rules hold by hand. " * 20
    posted = client.post(
        f"/issues/{inbox['busy']}/comments", json={"body": long}, headers=ADMIN
    )
    assert posted.status_code == 201, posted.text
    newest = next(
        group["newest"]
        for group in _desk_groups(client)
        if group["target_id"] == inbox["busy"]
    )
    assert newest["said"] == long[:200] and newest["clipped"] is True
    assert newest["next"] == {
        "tool": "get_issue_comment",
        "arguments": {"issue_id": inbox["busy"], "comment_id": posted.json()["id"]},
    }
    assert newest["authored_by"] == {"id": 1, "is_agent": False}


def test_notices_are_signals_and_the_idle_desks_move_stays_the_wait(inbox):
    """Nothing is asked of the owner and nothing is ready: the notices are
    beside the desk's moves, never one of them. The session-start hook is
    what says an idle session can mark them read and end
    (tests/test_hooks.py)."""
    client = inbox["client"]
    for issue in (inbox["busy"], inbox["quiet"]):
        closed = client.patch(
            f"/issues/{issue}", json={"status": "done"}, headers=ADMIN
        )
        assert closed.status_code == 200, closed.text
    desk = client.get("/desk", params={"group": "issue"}, headers=OWNER).json()
    (only,) = desk["next"]
    assert only["tool"] == "wait_for_events"
    assert sum(len(g["unread_ids"]) for g in desk["signals"]["notifications"]) == 9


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


# --- a long detail is clipped, a completion said in one line -----------------------

#: The operator's desk preview of five unread completions, each with a report
#: of about 2,500 characters: the measured bytes of `signals.notifications` in
#: the lean grouped desk, held as the agent-day ceilings are, with no headroom.
#: The same five groups are 16,201 bytes whole (GET /notifications/grouped),
#: each repeating its report as JSON; in Lane C's run with longer reports the
#: desk's preview reached 38 KB and the budget cut a To check row.
COMPLETIONS = 5
COMPLETED_PREVIEW_BYTES = 2_074


def _report(n: int) -> dict:
    return {
        "verdict": "PASS",
        "results": [
            {
                "condition": f"condition {k} of slice {n}",
                "state": "met",
                "note": f"checked by hand and by test {k}: " + "detail " * 50,
            }
            for k in range(6)
        ],
    }


@pytest.fixture
def completions(tmp_path) -> Any:
    """A seat completes five issues the operator created, each with a long
    report; the operator has read none of it."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = onboard_agent(client, email="terra@e.com", name="Terra")
        terra = client_as(app, token=seat)
        issues = []
        for n in range(COMPLETIONS):
            made = client.post(
                "/issues",
                json={"title": f"slice {n}", "assignee_id": seat["user"]["id"]},
                headers=ADMIN,
            )
            assert made.status_code == 201, made.text
            issue_id = made.json()["id"]
            tag = terra.get(f"/issues/{issue_id}").headers["etag"]
            lease = terra.post(
                f"/issues/{issue_id}/claim", json={}, headers={"If-Match": tag}
            )
            assert lease.status_code == 201, lease.text
            done = terra.post(
                f"/issues/{issue_id}/complete",
                json={"generation": lease.json()["generation"], **_report(n)},
            )
            assert done.status_code == 200, done.text
            issues.append(issue_id)
        yield {"app": app, "client": client, "issues": issues}


def test_five_unread_completions_preview_in_one_line_each(completions):
    client = completions["client"]
    desk = client.get(
        "/desk", params={"group": "issue", "lean": "true"}, headers=ADMIN
    ).json()
    groups = desk["signals"]["notifications"]
    assert sorted(group["target_id"] for group in groups) == completions["issues"]
    for group in groups:
        newest = group["newest"]
        assert newest["verb"] == "claim_completed"
        assert newest["detail"] == (
            "completed, verdict PASS; the report is on the issue"
        )
        assert newest["clipped"] is True
        assert newest["authored_by"]["is_agent"] is True
        assert "reported_completion_v1" not in json.dumps(group)
        assert newest["next"] == {
            "tool": "wait_for_events",
            "arguments": {
                "kind": "issue",
                "target": group["target_id"],
                "after": newest["next"]["arguments"]["after"],
                "limit": 1,
                "wait": 0,
            },
        }
    preview = _size(groups)
    whole = _size(
        client.get(
            "/notifications/grouped", params={"unread": True}, headers=ADMIN
        ).json()["items"]
    )
    assert whole > 5 * preview, (whole, preview)
    assert preview <= COMPLETED_PREVIEW_BYTES, preview


def test_the_call_a_clipped_detail_names_reads_the_event_whole(completions):
    """Over MCP, as the operator: following `next` answers the completion
    event itself, its report whole."""
    token = mint_token(completions["client"], scopes=["admin"], name="operator")
    operator = {
        "user": {"id": 1},
        "mcp_config": {
            "mcpServers": {
                "athena": {
                    "env": {
                        "ATHENA_TOKEN": token["token"],
                        mcp_server.PROFILE_ENV: "operator",
                    }
                }
            }
        },
    }
    server = mcp_server_for(completions["app"], operator, run_id="clipped")

    async def scene() -> tuple[dict, dict]:
        async with mcp_sessions(server) as (session,):

            async def call(tool: str, **arguments: Any) -> dict:
                result = await session.call_tool(tool, arguments)
                assert not result.isError, result.content
                return json.loads(result.content[0].text)

            desk = await call("my_desk")
            group = desk["signals"]["notifications"][0]
            named = group["newest"]["next"]
            return group, await call(named["tool"], **named["arguments"])

    group, read = run_agents(scene())
    (event,) = read["events"]
    assert event["verb"] == "claim_completed"
    assert event["target_id"] == group["target_id"]
    n = completions["issues"].index(group["target_id"])
    head, _, payload = event["detail"].partition("; reported_completion_v1 ")
    assert head.startswith("generation ")
    assert json.loads(payload) == _report(n)


def test_a_long_detail_is_cut_at_a_word_and_names_the_whole_event():
    row = {
        "id": 9,
        "event_id": 40,
        "actor_name": "Terra",
        "verb": "renamed",
        "target_kind": "issue",
        "target_id": 7,
        "detail": " ".join(f"word{n}" for n in range(200)),
        "event_at": "2026-12-04T10:00:00Z",
        "authored_by": {"id": 3, "is_agent": True},
    }
    event = notification_groups.compact_event(row)
    assert len(event["detail"]) <= notification_groups.DETAIL_CHARS
    assert row["detail"].startswith(event["detail"] + " ")
    assert event["clipped"] is True and event["authored_by"] == row["authored_by"]
    assert event["next"] == {
        "tool": "wait_for_events",
        "arguments": {
            "kind": "issue",
            "target": 7,
            "after": 39,
            "limit": 1,
            "wait": 0,
        },
    }
    # One that fits is whole and names nothing.
    short = notification_groups.compact_event({**row, "detail": "open → done"})
    assert short["detail"] == "open → done"
    assert "clipped" not in short and "next" not in short


GENERATION = "generation " + "a" * 32


@pytest.mark.parametrize(
    ("detail", "said"),
    [
        (GENERATION, "completed without a report"),
        (
            GENERATION + '; reported_completion_v1 {"verdict":"HOLD"}',
            "completed, verdict HOLD; the report is on the issue",
        ),
        (
            GENERATION + '; reported_completion_v1 {"verdict":"maybe"}',
            "completed with a report; the report is on the issue",
        ),
        (
            GENERATION + "; reported_completion_v1 [not json",
            "completed with a report; the report is on the issue",
        ),
    ],
)
def test_a_completion_is_said_in_one_line_with_only_a_known_verdict(detail, said):
    """The lease generation is not shown, nor the report's JSON; a verdict
    outside the closed set is not repeated."""
    row = {
        "id": 1,
        "event_id": 2,
        "actor_name": "Terra",
        "verb": "claim_completed",
        "target_kind": "issue",
        "target_id": 3,
        "detail": detail,
        "event_at": "2026-12-04T10:00:00Z",
        "authored_by": {"id": 3, "is_agent": True},
    }
    event = notification_groups.compact_event(row)
    assert event["detail"] == said and event["clipped"] is True
