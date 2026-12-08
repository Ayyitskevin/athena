"""Every cut says how to go on (measured specification M9).

WHY: on a ledger a year or three old, the reads an agent leans on cut their
answers and named no way past the cut. A seat's ``list_notifications`` said
``truncated: true, next: null`` once its inbox passed 200 rows, although the
server instructions say to repeat a truncated call with ``next``.
``get_issue_history`` kept the newest 33 to 36 items of a long issue with no
way back, 23 of them lease renewals. The work context's activity continuation
named ``wait_for_events`` without ``after``, which reads from the issue's first
event. And a fresh session's first ``wait_for_events`` started at the
workspace's first event, 1,439 calls from now on a one-year ledger, and did not
say so.

Pinned here: each of those continuations returns what was cut, the narrative
reads to an issue's start without skipping or repeating an item, consecutive
renewals are one item, and the first wait says how far behind it starts and
names the ``after`` that starts from now, which reveals no hidden event.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
import pytest

from support import (
    ADMIN,
    bearer,
    bootstrap,
    make_app,
    mcp_server_for,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

from athena.aegis import issue_narrative, lease_commands
from athena.core import activity, agent_run_checkins, db, run_context, tokens
from athena.core import run_control_commands, run_controls
from athena.mcp import results


def _text(result) -> dict[str, Any]:
    answer = json.loads("".join(block.text for block in result.content))
    assert not result.isError, answer
    return answer


def _call(server, *calls: tuple[str, dict]) -> list[dict]:
    async def play():
        async with mcp_sessions(server) as (session,):
            return [_text(await session.call_tool(name, args)) for name, args in calls]

    return run_agents(play())


def _issue(client: TestClient, title: str, **body: Any) -> int:
    made = client.post("/issues", json={"title": title, **body}, headers=ADMIN)
    assert made.status_code == 201, made.text
    return made.json()["id"]


# --- list_notifications: past the 200-row scan ----------------------------------


def test_a_grouped_inbox_past_its_scan_names_the_cursor_that_groups_the_rest(
    tmp_path,
):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = onboard_agent(client)
        seat_id = seat["user"]["id"]
        old, busy, other = (_issue(client, title) for title in ("old", "busy", "b2"))
        conn = db.connect(db_file)
        try:
            # 30 rows on `old` first, then 200 newer rows on two other issues:
            # one scan of 200 sees only `busy` and `b2`.
            for index in range(230):
                target = old if index < 30 else (busy if index % 2 else other)
                event = activity.record(
                    conn,
                    actor_id=1,
                    verb="commented",
                    target_kind="issue",
                    target_id=target,
                    detail=f"note {index}",
                    commit=False,
                    notify=False,
                )
                conn.execute(
                    "INSERT INTO notifications (user_id, event_id) VALUES (?, ?)",
                    (seat_id, event["id"]),
                )
            conn.commit()
        finally:
            conn.close()

        grouped = client.get("/notifications/grouped", headers=bearer(seat)).json()
        assert grouped["complete"] is False and grouped["has_more"] is True
        assert {g["target_id"] for g in grouped["items"]} == {busy, other}
        older = client.get(
            "/notifications/grouped",
            params={"cursor": grouped["next_cursor"]},
            headers=bearer(seat),
        ).json()
        assert [g["target_id"] for g in older["items"]] == [old]
        assert older["items"][0]["count"] == 30
        assert older["has_more"] is False and older["next_cursor"] is None
        refused = client.get(
            "/notifications/grouped", params={"cursor": "x"}, headers=bearer(seat)
        )
        assert refused.status_code == 422, refused.text

        server = mcp_server_for(app, seat, run_id="cuts", profile="seat")
        (first,) = _call(server, ("list_notifications", {}))
        assert first["truncated"] is True
        assert set(first["next"]) == {"cursor"}
        (rest,) = _call(server, ("list_notifications", first["next"]))
        assert [g["target_id"] for g in rest["items"]] == [old]
        assert rest["truncated"] is False and rest["next"] is None


def test_more_groups_than_the_page_holds_says_so(tmp_path):
    """A complete scan with more groups than `limit` used to answer without
    saying it was cut."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = onboard_agent(client)
        targets = [_issue(client, f"issue {n}") for n in range(3)]
        conn = db.connect(db_file)
        try:
            for target in targets:
                event = activity.record(
                    conn,
                    actor_id=1,
                    verb="commented",
                    target_kind="issue",
                    target_id=target,
                    detail="hello",
                    commit=False,
                    notify=False,
                )
                conn.execute(
                    "INSERT INTO notifications (user_id, event_id) VALUES (?, ?)",
                    (seat["user"]["id"], event["id"]),
                )
            conn.commit()
        finally:
            conn.close()
        server = mcp_server_for(app, seat, run_id="cuts", profile="seat")
        first, rest = _call(
            server,
            ("list_notifications", {"limit": 2}),
            ("list_notifications", {"limit": 2, "offset": 2}),
        )
        assert first["truncated"] is True and first["next"] == {"offset": 2}
        assert rest["truncated"] is False
        shown = [g["target_id"] for g in first["items"] + rest["items"]]
        assert sorted(shown) == sorted(targets)


# --- get_issue_history: renewals collapse, and pages read to the start ------------


def _actor(conn, user_id):
    return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def _long_story(conn, issue_id: int, agent_id: int) -> None:
    """Three possessions: renewals in runs, a handoff with evidence, a check-in
    and a steer, then a completion."""
    from athena.aegis import issue_etags, issues

    def claim(generation=None, run="story-run"):
        token = run_context.set_run_id(run)
        try:
            current = issues.get_issue(conn, issue_id)
            return lease_commands.claim_issue(
                conn,
                actor=_actor(conn, agent_id),
                issue_id=issue_id,
                if_match=[issue_etags.current_etag(conn, current)],
                generation=generation,
            )
        finally:
            run_context.reset_run_id(token)

    lease = claim()
    for _ in range(7):
        lease = claim(lease["generation"])
    handoff = lease_commands.yield_claim(
        conn,
        actor=_actor(conn, agent_id),
        issue_id=issue_id,
        generation=lease["generation"],
        reason="blocked",
        note="Waiting on a decision.",
        attempted_work="Tried the obvious path.",
        evidence=["the failing test", "the log line"],
        blocking_question="Which path?",
        resume_instructions="Pick one.",
    )
    lease = claim()
    lease_commands.resume_claim_handoff(
        conn,
        actor=_actor(conn, agent_id),
        issue_id=issue_id,
        handoff_token=handoff["handoff_token"],
        generation=lease["generation"],
    )
    cred = tokens.create_token(
        conn, user_id=agent_id, name="story", scopes=["read"], commit=True
    )
    agent_run_checkins.upsert_checkin(
        conn, agent_id=agent_id, run_id="story-run", token_id=cred["id"]
    )
    conn.commit()
    run_control_commands.create_control(
        conn,
        actor=_actor(conn, 1),
        run_id="story-run",
        kind=run_controls.KIND_STEER,
        payload="use approach B",
        ttl_seconds=600,
    )
    for _ in range(5):
        lease = claim(lease["generation"])
    lease_commands.complete_claim(
        conn,
        actor=_actor(conn, agent_id),
        issue_id=issue_id,
        generation=lease["generation"],
    )


@pytest.fixture
def story(tmp_path, clock):
    # The clock is held still (requested before the app, as the fixture asks),
    # so the whole story is stamped with one second. A run control or a
    # check-in is told with the first event at or after its moment, and stamps
    # have one-second resolution: on the system clock, a second that turned
    # inside the first run of renewals put the steer and the check-in inside
    # that run and split it (7 read as 4 and 3). That failed this file on a
    # slow CI shard and on no local run. The tests below are about collapsing
    # and paging, not about where the second falls.
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = onboard_agent(client)
        issue_id = _issue(client, "A long story")
        delegated = client.post(
            f"/issues/{issue_id}/delegate",
            json={"user_id": seat["user"]["id"]},
            headers=ADMIN,
        )
        assert delegated.status_code == 201, delegated.text
        conn = db.connect(db_file)
        try:
            _long_story(conn, issue_id, seat["user"]["id"])
        finally:
            conn.close()
        yield app, client, db_file, issue_id


def test_consecutive_renewals_by_one_holder_are_one_item(story):
    _, client, _, issue_id = story
    whole = client.get(f"/issues/{issue_id}/history?limit=200", headers=ADMIN).json()
    renewals = [item for item in whole["items"] if "renewals" in item]
    assert [item["renewals"] for item in renewals] == [5, 7]
    assert all("lease renewed" in item["summary"] for item in renewals)
    assert renewals[0]["summary"].split(", last at ")[1].startswith(renewals[0]["at"])
    assert renewals[0]["first_at"] <= renewals[0]["at"]
    # No other item is a renewal: twelve renewal events read as two items.
    assert not any("lease renewed (" in item["summary"] for item in whole["items"])


def _signature(item: dict) -> tuple:
    # A handoff's evidence items share its source: the summary tells them
    # apart. Only theirs: a check-in's summary carries its age, which moves
    # between two reads.
    return (
        item["signal"],
        item["source"]["kind"],
        str(item["source"]["id"]),
        item["summary"] if item["signal"] == "evidence" else None,
    )


@pytest.mark.parametrize("limit", [1, 2, 3, 5])
def test_pages_read_to_the_start_with_nothing_skipped_or_repeated(story, limit):
    _, client, _, issue_id = story
    whole = client.get(f"/issues/{issue_id}/history?limit=200", headers=ADMIN).json()
    assert whole["has_more"] is False and whole["next_cursor"] is None
    pages, params = [], {"limit": limit}
    while True:
        page = client.get(
            f"/issues/{issue_id}/history", params=params, headers=ADMIN
        ).json()
        assert len(page["items"]) <= limit
        pages.extend(page["items"])
        if not page["has_more"]:
            break
        assert page["clipped"] or page["window"]["events_clipped"]
        params = {"limit": limit, "cursor": page["next_cursor"]}
        assert len(pages) <= len(whole["items"]), "a page repeated an item"
    # One read that sees everything and the pages tell the same story, in the
    # same order, except that a page ends inside one event's items only when
    # they alone pass the limit; then the rest of that event's lane items or
    # evidence is not repeated.
    paged = [_signature(item) for item in pages]
    told = [_signature(item) for item in whole["items"]]
    assert len(set(paged)) == len(paged)
    assert [s for s in told if s in set(paged)] == paged
    owned = {s for s in told if s[1] == "activity"}
    assert owned <= set(paged), "an event's own item was skipped"
    if limit >= 3:
        assert paged == told


def test_an_unknown_history_cursor_is_refused(story):
    _, client, _, issue_id = story
    refused = client.get(
        f"/issues/{issue_id}/history", params={"cursor": "nope"}, headers=ADMIN
    )
    assert refused.status_code == 422, refused.text


def test_the_tool_names_the_cursor_that_reads_on_and_it_returns_older_items(
    story,
):
    app, client, _, issue_id = story
    operator = onboard_agent(client, email="op@e.com", name="Op", scopes=("admin",))
    server = mcp_server_for(app, operator, run_id="cuts", profile="operator")
    (first,) = _call(server, ("get_issue_history", {"issue_id": issue_id, "limit": 2}))
    named = first["_truncated"]["items"]["next"]
    assert named["tool"] == "get_issue_history"
    assert set(named["arguments"]) == {"issue_id", "cursor", "limit"}
    (second,) = _call(server, (named["tool"], named["arguments"]))
    shown = {_signature(item) for item in first["items"]}
    assert second["items"] and not shown & {
        _signature(item) for item in second["items"]
    }
    assert max(item["at"] for item in second["items"]) <= min(
        item["at"] for item in first["items"]
    )


def test_over_the_budget_the_route_is_asked_again_for_what_fits():
    pages = {
        5: {"items": ["x" * 40] * 5, "next_cursor": "c5"},
        2: {"items": ["x" * 40] * 2, "next_cursor": "c2"},
    }
    asked = []

    def fetch(rows):
        asked.append(rows)
        return dict(pages.get(rows, pages[2]))

    def reader(answer, rows):
        return {"tool": "t", "arguments": {"cursor": answer["next_cursor"]}}

    with results.budget(200):
        answer = results.cursor_object(fetch, limit=5, field="items", reader=reader)
    assert asked[0] == 5 and asked[-1] < 5
    assert results.serialized_size(answer) <= 200
    # The cursor named is the one the route handed out for the rows shown.
    assert (
        answer["_truncated"]["items"]["next"]["arguments"]["cursor"]
        == (pages.get(asked[-1], pages[2])["next_cursor"])
    )


def test_the_narrative_keeps_each_renewal_for_the_browser_timeline(story):
    _, _, db_file, issue_id = story
    conn = db.connect(db_file)
    try:
        apart = issue_narrative.build_issue_narrative(
            conn,
            issue_id,
            actor=_actor(conn, 1),
            limit=200,
            collapse_renewals=False,
        )
    finally:
        conn.close()
    assert sum("lease renewed (" in item["summary"] for item in apart["items"]) == 12


# --- the work context's activity cut ---------------------------------------------


def test_the_work_context_activity_cut_reads_on_from_the_cut(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = onboard_agent(client)
        issue_id = _issue(client, "Big", body="The long brief. " * 1_900)
        conn = db.connect(db_file)
        try:
            for index in range(28):
                activity.record(
                    conn,
                    actor_id=1,
                    verb="commented",
                    target_kind="issue",
                    target_id=issue_id,
                    detail=f"step {index} " + "detail " * 30,
                    commit=True,
                    notify=False,
                )
        finally:
            conn.close()
        server = mcp_server_for(app, seat, run_id="cuts", profile="seat")
        (packet,) = _call(server, ("get_issue_work_context", {"issue_id": issue_id}))
        cut = packet["_truncated"]["recent_activity.items"]
        named = cut["next"]
        assert named["tool"] == "wait_for_events"
        assert named["arguments"]["after"] is not None
        shown = {item["id"] for item in packet["recent_activity"]["items"]}
        (more,) = _call(server, (named["tool"], named["arguments"]))
        returned = [event["id"] for event in more["events"]]
        assert returned and not shown & set(returned)
        assert len(returned) == cut["total_items"] - len(shown)
        assert returned == sorted(returned)
        assert max(returned) < min(shown)


# --- the first wait_for_events: how far behind, and from now -----------------------


def test_the_first_wait_says_how_far_behind_and_names_the_after_from_now(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = onboard_agent(client)
        for n in range(6):
            _issue(client, f"visible {n}")
        private = client.post(
            "/projects",
            json={"name": "Private", "key": "PRV", "visibility": "private"},
            headers=ADMIN,
        )
        assert private.status_code == 201, private.text
        hidden = _issue(client, "hidden", project_id=private.json()["id"])
        conn = db.connect(db_file)
        try:
            newest = conn.execute("SELECT MAX(id) AS m FROM activity").fetchone()["m"]
            hidden_ids = {
                row["id"]
                for row in conn.execute(
                    "SELECT id FROM activity WHERE target_kind = 'issue' "
                    "AND target_id = ?",
                    (hidden,),
                )
            }
        finally:
            conn.close()
        assert newest in hidden_ids

        server = mcp_server_for(app, seat, run_id="cuts", profile="seat")
        first, caught_up, again = _call(
            server,
            ("wait_for_events", {"wait": 0, "limit": 2}),
            ("wait_for_events", {"wait": 0, "after": None}),
            ("wait_for_events", {"wait": 0}),
        )
        behind = first["behind"]
        visible = client.get("/activity", params={"limit": 1}, headers=bearer(seat))
        latest_visible = visible.json()[0]["id"]
        assert behind["from_now"] == {"after": latest_visible}
        assert behind["from_now"]["after"] not in hidden_ids
        assert behind["events"] > len(first["events"]) and behind["capped"] is False
        assert behind["oldest_at"] == first["events"][0]["created_at"]
        # The session goes on from its last answer: no `behind` once it has one.
        assert "behind" not in caught_up and "behind" not in again

        (now,) = _call(
            mcp_server_for(app, seat, run_id="cuts-2", profile="seat"),
            ("wait_for_events", {"wait": 0, "after": behind["from_now"]["after"]}),
        )
        assert now["events"] == [] and now["has_more"] is False
        assert "behind" not in now
