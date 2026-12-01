"""W3C trace context on writes, rebuilt (operator specification O5, D72).

WHY: a seat that writes to Athena usually also writes spans to a tracing
system, and an operator wants to go from an Athena event to its trace and back.
PR #442 carried the pair on writes but stored it as a suffix on the event's
`detail`, which every structured reader of detail then had to see through. O5
keeps #442's validation, its rule of dropping a malformed value rather than
refusing the write, and its rule that a trace grants nothing, and changes where
the trace lives (`activity_event_traces`, beside the event) and who can use it:
`trace_id` on the event feed and a filter to come back from a trace, a link on
the issue, run and lineage pages, and athena-mcp's session default from
`TRACEPARENT` and `TRACESTATE`.
"""

from __future__ import annotations

import logging
import sqlite3

from fastapi.testclient import TestClient
import pytest

from athena import config
from athena.core import activity, db, trace_context
from athena.main import create_app
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient

H1 = {"X-Athena-Actor": "1"}
TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACESTATE = "congo=t61rcWkgMzE,rojo=00f067aa0ba902b7"
TRACE = {"traceparent": TRACEPARENT, "tracestate": TRACESTATE}
OTHER = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
LOGGER = "athena"


# --- 1. the shape (PR #442's cases, unchanged) -----------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (TRACEPARENT, TRACEPARENT),
        # A higher version may carry more fields; the first four are what we keep.
        (
            "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra",
            "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        ),
        ("  " + TRACEPARENT + "  ", TRACEPARENT),
        (None, None),
        ("", None),
        ("garbage", None),
        # version ff is reserved; version 00 has exactly four fields
        ("ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01", None),
        ("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra", None),
        # all-zero ids are invalid
        ("00-00000000000000000000000000000000-00f067aa0ba902b7-01", None),
        ("00-4bf92f3577b34da6a3ce929d0e0e4736-0000000000000000-01", None),
        # uppercase hex, wrong lengths, wrong separators
        ("00-4BF92F3577B34DA6A3CE929D0E0E4736-00f067aa0ba902b7-01", None),
        ("00-4bf92f3577b34da6a3ce929d0e0e473-00f067aa0ba902b7-01", None),
        ("00_4bf92f3577b34da6a3ce929d0e0e4736_00f067aa0ba902b7_01", None),
        ("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-1", None),
    ],
)
def test_traceparent_shape_is_validated(raw, expected):
    assert trace_context.parse_traceparent(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        (TRACESTATE, TRACESTATE),
        ("congo=t61rcWkgMzE , rojo=00f067aa0ba902b7", TRACESTATE),
        ("a@vendor=1,b=2", "a@vendor=1,b=2"),
        (",,congo=1,,", "congo=1"),
        (None, None),
        ("", None),
        ("novalue", None),
        ("Key=upper", None),
        ("k=has=equals", None),
        ("k=has,comma", None),  # the comma splits off a member with no value
        ("dup=1,dup=2", None),
        (",".join(f"k{i}=v" for i in range(33)), None),
        ("k=" + "v" * 257, None),
        ("k=" + "v" * 500 + ",j=" + "w" * 100, None),  # over 512 in all
    ],
)
def test_tracestate_shape_is_validated(raw, expected):
    assert trace_context.parse_tracestate(raw) == expected


def test_tracestate_without_a_traceparent_is_dropped(caplog):
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        token = trace_context.set_client_trace(None, TRACESTATE)
        try:
            assert trace_context.get_trace() is None
        finally:
            trace_context.reset_trace(token)
    assert "trace context dropped: tracestate without a valid traceparent" in (
        caplog.text
    )


def test_a_filter_names_a_trace_id_and_nothing_else():
    assert trace_context.trace_id(TRACEPARENT) == TRACE_ID
    assert trace_context.is_trace_id(TRACE_ID)
    for value in ("0" * 32, TRACE_ID.upper(), TRACE_ID[:-1], None, 7):
        assert not trace_context.is_trace_id(value)


# --- the board ----------------------------------------------------------------


@pytest.fixture
def board(tmp_path):
    database = tmp_path / "trace.db"
    app = create_app(database)
    with TestClient(app) as admin:
        admin.post(
            "/users", json={"email": "ann@e.com", "name": "Ann", "password": "pw"}
        )
        admin.headers.update(H1)
        reader = admin.post(
            "/users/onboard_agent",
            json={"email": "ro@e.com", "name": "Reader", "scopes": ["read"]},
        )
        assert reader.status_code == 201, reader.text
        reader_token = reader.json()["token"]["token"]
        yield {
            "app": app,
            "database": database,
            "admin": admin,
            "reader": TestClient(
                app, headers={"Authorization": f"Bearer {reader_token}"}
            ),
        }


def _traces(database) -> list[tuple]:
    conn = sqlite3.connect(database)
    try:
        return conn.execute(
            "SELECT event_id, trace_id, traceparent, tracestate "
            "FROM activity_event_traces ORDER BY event_id"
        ).fetchall()
    finally:
        conn.close()


# --- 2. stored beside the event, never in it -------------------------------------


def test_a_valid_trace_is_stored_beside_the_event(board):
    admin = board["admin"]
    issue = admin.post("/issues", json={"title": "traced"}, headers=TRACE).json()
    event = admin.get("/events", params={"kind": "issue", "target": issue["id"]}).json()
    (created,) = event["events"]
    assert created["trace_id"] == TRACE_ID
    # detail is the recorder's own text: no suffix for any reader to strip.
    assert created["detail"] == ""
    assert _traces(board["database"]) == [
        (created["id"], TRACE_ID, TRACEPARENT, TRACESTATE)
    ]


def test_a_malformed_trace_is_dropped_and_the_write_succeeds(board, caplog):
    admin = board["admin"]
    caplog.set_level(logging.WARNING, logger=LOGGER)
    bad = "00-" + "z" * 32 + "-00f067aa0ba902b7-01"
    response = admin.post(
        "/issues", json={"title": "bad"}, headers={"traceparent": bad}
    )
    assert response.status_code == 201
    assert _traces(board["database"]) == []
    assert "trace context dropped: traceparent" in caplog.text
    assert bad not in caplog.text
    # A bad state beside a good parent: the parent is kept alone.
    admin.post(
        "/issues",
        json={"title": "half"},
        headers={"traceparent": TRACEPARENT, "tracestate": "Key=upper"},
    )
    ((_event, trace_id, parent, state),) = _traces(board["database"])
    assert (trace_id, parent, state) == (TRACE_ID, TRACEPARENT, None)


def test_an_untraced_event_reads_exactly_as_before(board):
    admin = board["admin"]
    admin.post("/issues", json={"title": "plain"})
    admin.post("/issues", json={"title": "traced"}, headers=TRACE)
    plain, traced = admin.get("/events", params={"kind": "issue"}).json()["events"]
    assert "trace_id" not in plain
    assert set(traced) - set(plain) == {"trace_id"}


def test_trace_context_never_changes_who_may_do_what(board):
    admin, reader = board["admin"], board["reader"]
    bait = {
        "traceparent": TRACEPARENT,
        "tracestate": "athena=admin,role=admin,scope=issue:write",
    }
    refused_plain = reader.post("/issues", json={"title": "no"})
    refused_traced = reader.post(
        "/issues", json={"title": "no"}, headers={**bait, "X-Athena-Run": "t-reader"}
    )
    assert refused_plain.status_code == refused_traced.status_code == 403
    assert reader.get("/activity/chain", headers=bait).status_code == 403
    # Positive control: the admin writes with and without it.
    assert admin.post("/issues", json={"title": "yes"}).status_code == 201
    assert (
        admin.post(
            "/issues", json={"title": "yes"}, headers={**bait, "X-Athena-Run": "t-a"}
        ).status_code
        == 201
    )
    conn = db.connect(board["database"])
    try:
        created = activity.list_activity(conn, verb="created", limit=100)
    finally:
        conn.close()
    assert {event["actor_id"] for event in created} == {1}


def test_imported_history_carries_no_trace(board):
    conn = db.connect(board["database"])
    try:
        token = trace_context.set_client_trace(TRACEPARENT, TRACESTATE)
        try:
            native = activity.record(
                conn,
                actor_id=1,
                verb="commented",
                target_kind="issue",
                target_id=1,
                commit=True,
            )
            foreign = activity.record(
                conn,
                actor_id=1,
                verb="commented",
                target_kind="issue",
                target_id=1,
                imported_at="2026-11-08T00:00:00Z",
                commit=True,
            )
        finally:
            trace_context.reset_trace(token)
        assert activity.event_traces(conn, [native["id"], foreign["id"]]) == {
            native["id"]: TRACE_ID
        }
        # The table refuses a trace for imported history even when asked.
        with pytest.raises(sqlite3.IntegrityError, match="native activity event"):
            conn.execute(
                "INSERT INTO activity_event_traces (event_id, trace_id, traceparent) "
                "VALUES (?, ?, ?)",
                (foreign["id"], TRACE_ID, TRACEPARENT),
            )
        # And a recorded trace cannot be changed or removed.
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM activity_event_traces")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE activity_event_traces SET tracestate = 'x=1'")
    finally:
        conn.close()


# --- 3. the way back from a trace -------------------------------------------------


def test_the_feed_filters_to_one_trace(board):
    admin = board["admin"]
    admin.post("/issues", json={"title": "one"}, headers=TRACE)
    admin.post("/issues", json={"title": "other"}, headers={"traceparent": OTHER})
    admin.post("/issues", json={"title": "none"})
    feed = admin.get("/events", params={"trace_id": TRACE_ID}).json()
    assert [event["trace_id"] for event in feed["events"]] == [TRACE_ID]
    assert admin.get("/events", params={"trace_id": "nope"}).status_code == 422
    # A reader sees only what it may read: the filter narrows, never widens.
    assert (
        board["reader"].get("/events", params={"trace_id": TRACE_ID}).status_code == 200
    )


# --- 4. a link on the issue, run and lineage pages --------------------------------


def test_the_pages_link_a_traced_event_to_the_tracing_ui(board, monkeypatch):
    admin = board["admin"]
    monkeypatch.setattr(
        config,
        "TRACE_URL_TEMPLATE",
        "https://grafana.example/explore?traceId={trace_id}",
    )
    issue = admin.post(
        "/issues", json={"title": "linked"}, headers={**TRACE, "X-Athena-Run": "r1"}
    ).json()
    link = f'href="https://grafana.example/explore?traceId={TRACE_ID}"'
    pages = {
        "issue": admin.get(f"/aegis/issues/{issue['id']}").text,
        "runs": admin.get("/aegis/activity/runs", params={"actor": 1}).text,
        "lineage": admin.get("/aegis/activity/runs/r1/lineage").text,
    }
    for name, page in pages.items():
        assert link in page, name
    # Without a template, no link: the trace stays in the data.
    monkeypatch.setattr(config, "TRACE_URL_TEMPLATE", "")
    assert "traceId" not in admin.get(f"/aegis/issues/{issue['id']}").text
    assert trace_context.trace_url(TRACE_ID) is None


def test_a_link_is_made_only_for_a_trace_id(monkeypatch):
    monkeypatch.setattr(config, "TRACE_URL_TEMPLATE", "https://t.example/{trace_id}")
    assert trace_context.trace_url(TRACE_ID) == f"https://t.example/{TRACE_ID}"
    assert trace_context.trace_url("<script>") is None
    assert trace_context.trace_url(None) is None


# --- 5. athena-mcp's session default ---------------------------------------------


def test_the_session_trace_comes_from_the_environment(board, capsys):
    assert mcp_server.session_trace({}) is None
    assert (
        mcp_server.session_trace({"TRACEPARENT": TRACEPARENT, "TRACESTATE": TRACESTATE})
        == TRACE
    )
    assert mcp_server.session_trace({"TRACEPARENT": "garbage"}) is None
    assert "TRACEPARENT is not a valid W3C traceparent" in capsys.readouterr().err
    kept = mcp_server.session_trace({"TRACEPARENT": TRACEPARENT, "TRACESTATE": "X=1"})
    assert kept == {"traceparent": TRACEPARENT}
    err = capsys.readouterr().err
    assert "TRACESTATE is not a valid W3C tracestate" in err and "X=1" not in err

    # Every request the session makes carries it, so its events name the trace.
    client = AthenaClient(
        client=TestClient(board["app"], headers=H1), trace=TRACE, run_id="mcp-s"
    )
    created = client.create_issue(title="from the session")
    events = board["admin"].get(
        "/events", params={"kind": "issue", "target": created["id"]}
    )
    assert events.json()["events"][0]["trace_id"] == TRACE_ID
