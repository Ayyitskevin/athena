"""An MCP session checks its own run in (Q8.1 of
docs/plans/archive/CONVERSATION_SPEC.md).

WHY: in the mock run no agent sent a check-in, because nothing an agent reads
makes a model stop work to call a tool every minute. After the stale threshold
each of their claims read "missed its check-in" on the operator's card, so the
card flagged every agent that was simply working. The process that the
check-in is about now sends it. These tests hold when it does and does not,
and that a claim held by a live session is no longer raised.
"""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient
import pytest
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

from athena.aegis import fleet_work
from athena.core import db, users
from athena.mcp import checkins
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient, AthenaError


def _seat(app, onboarded, run_id="sol-run-1"):
    return AthenaClient(
        client=TestClient(app, headers=bearer(onboarded)), run_id=run_id
    )


def _checkin(db_file, run_id):
    conn = db.connect(db_file)
    try:
        return conn.execute(
            "SELECT agent_id, run_id, first_seen_at, last_seen_at "
            "FROM agent_run_checkins WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    finally:
        conn.close()


def test_a_session_checks_in_from_its_first_write_and_not_before(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        seat = _seat(app, sol)
        beats = checkins.SessionCheckins(seat, interval=45)

        # A session that has only read has no run to speak of.
        seat.whoami()
        assert beats.beat() is True and beats.sent == 0
        assert _checkin(db_file, "sol-run-1") is None

        seat.create_issue(title="the first write")
        assert seat.writes == 1
        assert beats.beat() is True and beats.sent == 1
        row = _checkin(db_file, "sol-run-1")
        assert row is not None and row["agent_id"] == sol["user"]["id"]

        # A check-in is not a write: it never arms itself, and each beat is one.
        assert seat.writes == 1
        assert beats.beat() is True and beats.sent == 2


def test_a_claim_held_by_a_live_session_is_not_raised_as_silent(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        seat = _seat(app, sol)
        work = client.post(
            "/issues",
            json={"title": "long task", "assignee_id": sol["user"]["id"]},
            headers=ADMIN,
        ).json()
        seat.claim_issue(work["id"], if_match=seat.get_issue(work["id"])["_etag"])

        def reasons():
            conn = db.connect(db_file)
            try:
                rows = fleet_work.build_active_work(conn, viewer=None)["items"]
            finally:
                conn.close()
            (row,) = [r for r in rows if r["issue"]["id"] == work["id"]]
            return row["attention_reasons"]

        # The claim is two minutes old and nobody has checked in: raised.
        conn = db.connect(db_file)
        try:
            conn.execute(
                "UPDATE issue_leases SET claimed_at = datetime('now', '-120 seconds')"
            )
            conn.execute(
                "UPDATE activity SET created_at = datetime('now', '-120 seconds') "
                "WHERE verb = 'claimed'"
            )
            conn.commit()
        finally:
            conn.close()
        assert "checkin_missing" in reasons()

        # The session's own beat is the check-in the card was waiting for.
        beats = checkins.SessionCheckins(seat, interval=45)
        assert beats.beat() is True and beats.sent == 1
        assert not {"checkin_missing", "checkin_stale"} & set(reasons())


def test_a_person_s_session_sends_none_and_is_refused_nothing(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        minted = client.post(
            "/tokens",
            json={"name": "ann-cli", "scopes": ["read", "issue:write"]},
            headers=ADMIN,
        )
        assert minted.status_code == 201, minted.text
        ann = AthenaClient(
            client=TestClient(app, headers=bearer(minted.json())), run_id="ann-run"
        )
        ann.create_issue(title="a person's write")
        beats = checkins.SessionCheckins(ann, interval=45)
        # A check-in is an agent's: asked once who this is, then never again.
        assert beats.beat() is False and beats.sent == 0
        assert _checkin(db_file, "ann-run") is None
        conn = db.connect(db_file)
        try:
            refused = conn.execute(
                "SELECT COUNT(*) AS n FROM activity WHERE actor_id = ? "
                "AND verb LIKE '%refus%'",
                (users.get_user(conn, 1)["id"],),
            ).fetchone()["n"]
        finally:
            conn.close()
        assert refused == 0


class _Fake:
    """A client whose answers a test chooses: no HTTP, no clock."""

    def __init__(self, heartbeat):
        self.writes = 1
        self._heartbeat = heartbeat
        self.beats = 0

    def whoami(self):
        return {"is_agent": True}

    def heartbeat_agent_run(self):
        self.beats += 1
        return self._heartbeat(self.beats)


def _refusal(status):
    def answer(_count):
        raise AthenaError(
            method="PUT",
            path="/agent-runs/heartbeat",
            status_code=status,
            detail="refused",
            code=None,
        )

    return answer


@pytest.mark.parametrize("status", [401, 403])
def test_an_answer_that_will_not_change_ends_the_check_ins(status):
    beats = checkins.SessionCheckins(_Fake(_refusal(status)), interval=45)
    assert beats.beat() is False and beats.sent == 0


@pytest.mark.parametrize("status", [409, 429, 500])
def test_any_other_failure_is_tried_again_and_never_raised(status):
    beats = checkins.SessionCheckins(_Fake(_refusal(status)), interval=45)
    assert beats.beat() is True and beats.sent == 0

    def unreachable(_count):
        raise OSError("connection refused")

    down = checkins.SessionCheckins(_Fake(unreachable), interval=45)
    assert down.beat() is True and down.sent == 0


def test_the_timer_beats_until_the_session_ends():
    seen = threading.Event()

    def answer(count):
        if count >= 3:
            seen.set()
        return {}

    fake = _Fake(answer)
    beats = checkins.SessionCheckins(fake, interval=0.01)
    beats.start()
    beats.start()  # a second start is the same timer, not a second one
    try:
        assert seen.wait(5), "the timer never beat three times"
    finally:
        beats.stop()
    after = fake.beats
    assert beats.sent == after >= 3
    # Stopped with the session: nothing beats after it.
    assert not seen.wait(0.05) or fake.beats == after


def test_zero_turns_it_off_and_a_typo_stops_the_server():
    assert checkins.interval_from_env({}) == 45.0
    assert checkins.interval_from_env({checkins.ENV: " 20 "}) == 20.0
    assert checkins.interval_from_env({checkins.ENV: "0"}) == 0.0
    off = checkins.SessionCheckins(_Fake(lambda count: {}), interval=0)
    off.start()
    assert off._thread is None
    for bad in ("soon", "-5", "nan", "inf"):
        with pytest.raises(ValueError, match=checkins.ENV):
            checkins.interval_from_env({checkins.ENV: bad})


def test_the_entry_point_runs_the_timer_for_as_long_as_it_serves(monkeypatch):
    calls: list[str] = []

    class _Timer:
        def __init__(self, client, *, interval):
            calls.append(f"made every {interval:g}s")

        def start(self):
            calls.append("started")

        def stop(self):
            calls.append("stopped")

    class _Served:
        def run(self):
            calls.append("served")

    monkeypatch.setenv("ATHENA_MCP_ALL_TOOLS", "1")
    monkeypatch.setenv("ATHENA_MCP_CHECKIN_SECONDS", "20")
    monkeypatch.delenv("ATHENA_MCP_PROFILE", raising=False)
    monkeypatch.setattr(mcp_server.checkins, "SessionCheckins", _Timer)
    monkeypatch.setattr(mcp_server, "build_server", lambda *a, **k: _Served())
    mcp_server.main()
    assert calls == ["made every 20s", "started", "served", "stopped"]


def test_the_entry_point_stops_on_a_mistyped_interval_before_it_serves(
    monkeypatch, capsys
):
    monkeypatch.setenv("ATHENA_MCP_CHECKIN_SECONDS", "often")
    monkeypatch.delenv("ATHENA_MCP_PROFILE", raising=False)
    monkeypatch.setattr(
        mcp_server, "build_server", lambda *a, **k: pytest.fail("it served")
    )
    with pytest.raises(SystemExit) as stop:
        mcp_server.main()
    assert stop.value.code == 2
    assert "ATHENA_MCP_CHECKIN_SECONDS" in capsys.readouterr().err
