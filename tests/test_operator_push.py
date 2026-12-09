"""What blocks agents reaches the operator (operator specification O4.1).

The push reads four rows of the ranked attention queue as the operator, sends
each once to the configured topic, sends a backlog as one counted message,
and tries a failed send again on the next pass.
"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi.testclient import TestClient
import pytest

from athena import config
from athena.aegis import fleet_attention, operator_push
from athena.core import db
from athena.main import create_app
from support import ADMIN, bearer, bootstrap, lapse_lease, onboard_agent

BASE = "https://athena.example"


class Poster:
    """Records what it is handed and answers as told."""

    def __init__(self, ok: bool = True):
        self.ok = ok
        self.sent: list[tuple[str, bytes, dict]] = []

    def __call__(self, url, body, headers):
        self.sent.append((url, body, headers))
        return (True, None) if self.ok else (False, "http 503")


def _pass(db_file, poster, *, fmt="ntfy", base=BASE) -> int:
    conn = db.connect(db_file)
    try:
        return operator_push.run_pass(
            conn, url="https://ntfy.example/ops", fmt=fmt, base=base, poster=poster
        )
    finally:
        conn.close()


def _approval_waiting(client) -> dict:
    """An agent gated on closing asks to close: one pending approval."""
    agent = onboard_agent(client)
    client.put(
        f"/approvals/policies/{agent['user']['id']}",
        json={"action_kind": "issue.close"},
        headers=ADMIN,
    )
    issue = client.post("/issues", json={"title": "gated"}, headers=bearer(agent))
    client.patch(
        f"/issues/{issue.json()['id']}", json={"status": "done"}, headers=bearer(agent)
    )
    return issue.json()


def _row(signal, *, reason="why", next_action="operator-link", source_id=1):
    return fleet_attention.AttentionRankItem(
        signal=signal,
        severity="high",
        source_kind="issue",
        source_id=source_id,
        owner_id=None,
        reason=reason,
        freshness="2026-11-30 12:00:00",
        examined=1,
        total=1,
        next_action=next_action,
        link="/admin/agents",
    )


def test_an_approval_waiting_is_pushed_once(tmp_path):
    db_file = tmp_path / "push.db"
    with TestClient(create_app(db_file)) as client:
        bootstrap(client)
        issue = _approval_waiting(client)

    poster = Poster()
    assert _pass(db_file, poster) == 1
    ((url, body, headers),) = poster.sent
    assert url == "https://ntfy.example/ops"
    assert headers["Title"] == "Athena: approval waiting"
    assert headers["Click"] == f"{BASE}/admin/agents"
    assert body.decode() == f"issue.close on issue #{issue['id']}"
    # Sent once: the next pass has nothing new.
    assert _pass(db_file, poster) == 0
    assert len(poster.sent) == 1


def test_a_failed_send_is_tried_again(tmp_path, caplog):
    db_file = tmp_path / "push.db"
    with TestClient(create_app(db_file)) as client:
        bootstrap(client)
        _approval_waiting(client)

    caplog.set_level(logging.WARNING, logger="athena.aegis.operator_push")
    assert _pass(db_file, Poster(ok=False)) == 0
    assert "operator push failed (http 503)" in caplog.text
    # The URL is not logged: a Slack-compatible one is a secret.
    assert "ntfy.example" not in caplog.text
    assert _pass(db_file, Poster()) == 1


def test_a_backlog_is_one_counted_message(tmp_path):
    db_file = tmp_path / "push.db"
    with TestClient(create_app(db_file)) as client:
        bootstrap(client)
    conn = db.connect(db_file)
    conn.executemany(
        "INSERT INTO approval_requests (action_kind, target_kind, target_id, "
        "requested_by) VALUES ('issue.close', 'issue', ?, 1)",
        [(n,) for n in range(1, 9)],
    )
    conn.commit()
    conn.close()

    poster = Poster()
    assert _pass(db_file, poster) == 8
    ((_url, body, headers),) = poster.sent
    assert headers["Title"] == "Athena: 8 things wait for you"
    assert body.decode() == "8 approvals"
    assert headers["Click"] == f"{BASE}{operator_push.DASHBOARD}"
    assert _pass(db_file, poster) == 0


def test_a_lapsed_claim_is_pushed_and_a_quiet_one_is_not(tmp_path, clock):
    db_file = tmp_path / "push.db"
    with TestClient(create_app(db_file)) as client:
        bootstrap(client)
        agent = onboard_agent(client)
        issue = client.post("/issues", json={"title": "held"}, headers=ADMIN).json()
        client.post(
            f"/issues/{issue['id']}/delegate",
            json={"user_id": agent["user"]["id"]},
            headers=ADMIN,
        )
        etag = client.get(f"/issues/{issue['id']}", headers=bearer(agent)).headers[
            "ETag"
        ]
        claimed = client.post(
            f"/issues/{issue['id']}/claim",
            headers={**bearer(agent, run="run-held"), "If-Match": etag},
        )
        assert claimed.status_code in (200, 201), claimed.text

    poster = Poster()
    # A live claim is not pushed, whatever its check-ins say.
    assert _pass(db_file, poster) == 0
    lapse_lease(clock, db_file, issue["id"])
    assert _pass(db_file, poster) == 1
    ((_url, body, headers),) = poster.sent
    assert headers["Title"] == "Athena: a claim lapsed"
    assert "lease_expired" in body.decode()


def test_only_rows_that_wait_on_the_operator_are_pushed():
    waits = operator_push.waits_on_the_operator
    assert waits(_row("pending_approval"))
    assert waits(_row("run_control_unread"))
    assert waits(_row("awaiting_input"))
    # An answered question waits on its agent.
    assert not waits(_row("awaiting_input", next_action="none"))
    assert waits(_row("claim_needs_attention", reason="lease_expired; checkin_stale"))
    assert not waits(_row("claim_needs_attention", reason="checkin_missing"))
    assert not waits(_row("open_blocker"))


def test_the_counted_message_names_each_kind():
    rows = [
        _row("pending_approval", source_id=1),
        _row("pending_approval", source_id=2),
        _row("awaiting_input", source_id=3),
        _row("run_control_unread", source_id=4),
        _row("claim_needs_attention", source_id=5),
        _row("claim_needs_attention", source_id=6),
    ]
    (message,) = operator_push.messages(rows)
    assert message.line == (
        "2 approvals, 1 question, 1 expired run control, 2 lapsed claims"
    )
    assert len(message.rows) == 6


def test_the_slack_format_is_one_escaped_text_field():
    (message,) = operator_push.messages(
        [_row("awaiting_input", reason="Sol asks: is <main> & prod the same?")]
    )
    body, headers = operator_push.wire(message, fmt="slack", base=BASE)
    assert headers == {"Content-Type": "application/json"}
    assert json.loads(body) == {
        "text": "Athena: a question for you: Sol asks: is &lt;main&gt; &amp; "
        f"prod the same? {BASE}/admin/agents"
    }


def test_without_a_public_base_the_path_is_in_the_line():
    (message,) = operator_push.messages([_row("pending_approval", reason="x")])
    body, headers = operator_push.wire(message, fmt="ntfy", base="")
    assert body.decode() == "x (/admin/agents)"
    assert "Click" not in headers


def test_nothing_is_pushed_without_an_operator(tmp_path):
    db_file = tmp_path / "empty.db"
    with TestClient(create_app(db_file)):
        pass
    conn = db.connect(db_file)
    try:
        assert operator_push.operator(conn) is None
        assert operator_push.due(conn) == []
    finally:
        conn.close()


def test_a_pass_uses_the_configured_topic_and_the_outbound_poster(
    tmp_path, monkeypatch
):
    db_file = tmp_path / "push.db"
    with TestClient(create_app(db_file)) as client:
        bootstrap(client)
        _approval_waiting(client)
    poster = Poster()
    timeouts = []
    monkeypatch.setattr(config, "NOTIFY_URL", "https://ntfy.example/configured")
    monkeypatch.setattr(config, "NOTIFY_FORMAT", "slack")
    monkeypatch.setenv("ATHENA_PUBLIC_BASE_URL", BASE + "/")
    monkeypatch.setattr(
        operator_push.outbound,
        "urllib_poster",
        lambda timeout: timeouts.append(timeout) or poster,
    )
    assert operator_push.push_pass(db_file) == 1
    ((url, body, _headers),) = poster.sent
    assert url == "https://ntfy.example/configured"
    assert json.loads(body)["text"].endswith(f"{BASE}/admin/agents")
    assert timeouts == [config.WEBHOOK_TIMEOUT_SECONDS]


def test_the_loop_survives_a_failed_pass_and_stops_when_cancelled(monkeypatch, caplog):
    passes = []

    def failing(db_path):
        passes.append(db_path)
        raise RuntimeError("database locked")

    async def stop_after_one(seconds):
        assert seconds == config.NOTIFY_INTERVAL_SECONDS
        raise asyncio.CancelledError

    monkeypatch.setattr(operator_push, "push_pass", failing)
    monkeypatch.setattr(operator_push.asyncio, "sleep", stop_after_one)
    caplog.set_level(logging.WARNING, logger="athena.aegis.operator_push")
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(operator_push.push_loop("athena.db"))
    assert passes == ["athena.db"]
    assert "operator push pass failed; loop continues" in caplog.text


def test_the_loop_runs_only_while_a_topic_is_set(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="athena")
    with TestClient(create_app(tmp_path / "off.db")) as client:
        assert client.app.state.background.state == "disabled"
    monkeypatch.setattr(config, "NOTIFY_URL", "https://ntfy.example/ops")
    monkeypatch.setattr(operator_push, "push_pass", lambda db_path: 0)
    with TestClient(create_app(tmp_path / "on.db")) as client:
        assert client.app.state.background.state == "running"
    assert "operator push started" in caplog.text
