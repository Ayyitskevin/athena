"""Cooperative agent-run check-in command and persistence regressions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import sqlite3
import threading

import pytest

from athena import config
from athena.aegis import issue_etags, issues, lease_commands
from athena.core import (
    agent_run_checkins,
    agent_run_commands,
    db,
    run_context,
    tokens,
    users,
)


def _open(db_path):
    conn = db.connect(db_path)
    db.migrate(conn)
    return conn


def _actor(
    conn,
    *,
    email="agent@example.com",
    name="Agent",
    is_agent=True,
    scopes=(tokens.ISSUE_WRITE_SCOPE,),
):
    user = users.create_user(
        conn,
        email=email,
        name=name,
        is_agent=is_agent,
        commit=True,
    )
    created = tokens.create_token(
        conn,
        user_id=user["id"],
        name=f"{name} token",
        scopes=scopes,
        commit=True,
    )
    actor = tokens.resolve_token(conn, created["token"])
    assert actor is not None
    return user, created, actor


def _assert_command_error(kind, callback):
    with pytest.raises(agent_run_commands.AgentRunCommandError) as caught:
        callback()
    assert caught.value.kind == kind


def test_migration_has_composite_identity_and_enforces_references(tmp_path):
    conn = _open(tmp_path / "schema.db")
    try:
        columns = conn.execute("PRAGMA table_info(agent_run_checkins)").fetchall()
        primary_key = {row["name"]: row["pk"] for row in columns if row["pk"]}
        assert primary_key == {"agent_id": 1, "run_id": 2}
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' "
            "AND name = 'idx_agent_run_checkins_recent'"
        ).fetchone()

        agent, token, _ = _actor(conn)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO agent_run_checkins "
                "(agent_id, run_id, last_token_id) VALUES (?, ?, ?)",
                (agent["id"], "   ", token["id"]),
            )
        conn.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO agent_run_checkins "
                "(agent_id, run_id, last_token_id) VALUES (?, ?, ?)",
                (agent["id"], "x" * 201, token["id"]),
            )
        conn.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO agent_run_checkins "
                "(agent_id, run_id, last_token_id) VALUES (?, ?, ?)",
                (agent["id"], "run", token["id"] + 1000),
            )
        conn.rollback()
    finally:
        conn.close()


@pytest.mark.parametrize(
    "raw",
    [
        None,
        42,
        "",
        "   ",
        "x" * 201,
        "line\nbreak",
        "run\n",
        "\trun",
        "nul\0byte",
        "del\x7fbyte",
        "lone-\ud800-surrogate",
        "bidi-\u202espoof",
        "zero-\u200bwidth",
        "line-\u2028separator",
    ],
)
def test_strict_run_id_rejects_malformed_values_without_changing_headers(raw):
    with pytest.raises(ValueError):
        run_context.strict_run_id(raw)

    # The older correlation-header boundary remains deliberately forgiving.
    assert run_context.normalize("x" * 201) == "x" * 200


def test_strict_run_id_accepts_trimmed_unicode():
    assert run_context.strict_run_id("  任務-🚀  ") == "任務-🚀"
    assert run_context.strict_run_id("  cafe\u0301  ") == "café"


def test_heartbeat_requires_agent_bearer_with_live_write_scope(tmp_path):
    conn = _open(tmp_path / "policy.db")
    try:
        agent, _, write_actor = _actor(conn)
        _, _, human_actor = _actor(
            conn,
            email="human@example.com",
            name="Human",
            is_agent=False,
        )
        _, _, read_actor = _actor(
            conn,
            email="reader@example.com",
            name="Reader",
            scopes=(tokens.READ_SCOPE,),
        )

        _assert_command_error(
            "unauthorized",
            lambda: agent_run_commands.heartbeat(conn, actor=None, run_id="run"),
        )
        _assert_command_error(
            "forbidden",
            lambda: agent_run_commands.heartbeat(conn, actor=human_actor, run_id="run"),
        )
        _assert_command_error(
            "forbidden",
            lambda: agent_run_commands.heartbeat(conn, actor=read_actor, run_id="run"),
        )
        header_actor = {**write_actor}
        header_actor.pop("_token_id")
        _assert_command_error(
            "forbidden",
            lambda: agent_run_commands.heartbeat(
                conn, actor=header_actor, run_id="run"
            ),
        )
        _assert_command_error(
            "invalid",
            lambda: agent_run_commands.heartbeat(
                conn, actor=write_actor, run_id="line\nbreak"
            ),
        )
        assert (
            conn.execute("SELECT COUNT(*) AS n FROM agent_run_checkins").fetchone()["n"]
            == 0
        )

        for index, scope in enumerate(
            (tokens.ISSUE_WRITE_SCOPE, tokens.DOCS_WRITE_SCOPE, tokens.ADMIN_SCOPE)
        ):
            if index == 0:
                actor = write_actor
            else:
                _, _, actor = _actor(
                    conn,
                    email=f"writer-{index}@example.com",
                    name=f"Writer {index}",
                    scopes=(scope,),
                )
            result = agent_run_commands.heartbeat(
                conn, actor=actor, run_id=f"scope-{scope}"
            )
            assert result["agent_id"] == actor["id"]
        assert agent["id"] == write_actor["id"]
    finally:
        conn.close()


def test_heartbeat_rechecks_database_authority_inside_transaction(tmp_path):
    conn = _open(tmp_path / "authority.db")
    try:
        agent, token, actor = _actor(conn)

        conn.execute(
            "UPDATE api_tokens SET scopes = ? WHERE id = ?",
            (tokens.READ_SCOPE, token["id"]),
        )
        conn.commit()
        forged_scope_actor = {
            **actor,
            "_token_scopes": (tokens.ISSUE_WRITE_SCOPE,),
        }
        _assert_command_error(
            "forbidden",
            lambda: agent_run_commands.heartbeat(
                conn, actor=forged_scope_actor, run_id="forged-scope"
            ),
        )

        conn.execute(
            "UPDATE api_tokens SET scopes = ? WHERE id = ?",
            (tokens.ISSUE_WRITE_SCOPE, token["id"]),
        )
        conn.commit()
        assert tokens.revoke_token(
            conn, user_id=agent["id"], token_id=token["id"], commit=True
        )
        _assert_command_error(
            "forbidden",
            lambda: agent_run_commands.heartbeat(conn, actor=actor, run_id="revoked"),
        )

        _, _, current_actor = _actor(
            conn,
            email="unmarked@example.com",
            name="Unmarked",
        )
        assert users.set_agent(conn, current_actor["id"], False, commit=True)
        _assert_command_error(
            "forbidden",
            lambda: agent_run_commands.heartbeat(
                conn, actor=current_actor, run_id="unmarked"
            ),
        )
        assert (
            conn.execute("SELECT COUNT(*) AS n FROM agent_run_checkins").fetchone()["n"]
            == 0
        )
    finally:
        conn.close()


def test_heartbeat_upsert_is_safe_and_keeps_first_seen(tmp_path):
    conn = _open(tmp_path / "upsert.db")
    try:
        agent, first_token, actor = _actor(conn)
        first = agent_run_commands.heartbeat(conn, actor=actor, run_id="  run-1  ")
        assert set(first) == {
            "agent_id",
            "run_id",
            "first_seen_at",
            "last_seen_at",
            "age_seconds",
            "reporting_state",
        }
        assert first["run_id"] == "run-1"
        assert first["reporting_state"] == agent_run_checkins.REPORTING_RECENTLY
        assert first["age_seconds"] >= 0

        conn.execute(
            "UPDATE agent_run_checkins SET first_seen_at = ?, last_seen_at = ? "
            "WHERE agent_id = ? AND run_id = ?",
            ("2000-01-01 00:00:00", "2000-01-01 00:00:00", agent["id"], "run-1"),
        )
        conn.commit()
        second_token = tokens.create_token(
            conn,
            user_id=agent["id"],
            name="rotated",
            scopes=(tokens.DOCS_WRITE_SCOPE,),
            commit=True,
        )
        second_actor = tokens.resolve_token(conn, second_token["token"])
        assert second_actor is not None

        refreshed = agent_run_commands.heartbeat(
            conn, actor=second_actor, run_id="run-1"
        )
        assert refreshed["first_seen_at"] == "2000-01-01 00:00:00"
        assert refreshed["last_seen_at"] != "2000-01-01 00:00:00"
        raw = conn.execute(
            "SELECT COUNT(*) AS n, MIN(last_token_id) AS token_id "
            "FROM agent_run_checkins WHERE agent_id = ? AND run_id = ?",
            (agent["id"], "run-1"),
        ).fetchone()
        assert raw["n"] == 1
        assert raw["token_id"] == second_token["id"]
        assert first_token["id"] != second_token["id"]
        assert "last_token_id" not in refreshed
    finally:
        conn.close()


def _hold_lease(conn, agent, actor, run_id):
    """``actor`` claims a fresh issue under ``run_id``: that run holds a lease."""
    issue = issues.create_issue(
        conn, title=f"held by {run_id}", body="", created_by=agent["id"], commit=True
    )
    conn.execute(
        "UPDATE issues SET assignee_id = ? WHERE id = ?", (agent["id"], issue["id"])
    )
    conn.commit()
    current = issues.get_issue(conn, issue["id"])
    token = run_context.set_run_id(run_id)
    try:
        return lease_commands.claim_issue(
            conn,
            actor=actor,
            issue_id=issue["id"],
            if_match=[issue_etags.current_etag(conn, current)],
            generation=None,
        )
    finally:
        run_context.reset_run_id(token)


def _seen(conn, agent_id, run_id, at):
    conn.execute(
        "UPDATE agent_run_checkins SET first_seen_at = ?, last_seen_at = ? "
        "WHERE agent_id = ? AND run_id = ?",
        (at, at, agent_id, run_id),
    )
    conn.commit()


def _runs(conn, agent_id):
    return {
        row["run_id"]
        for row in conn.execute(
            "SELECT run_id FROM agent_run_checkins WHERE agent_id = ?", (agent_id,)
        ).fetchall()
    }


def test_checkin_capacity_refuses_only_when_every_row_holds_a_lease(
    tmp_path, monkeypatch
):
    conn = _open(tmp_path / "capacity.db")
    try:
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 2)
        agent, _, actor = _actor(conn)
        for run_id in ("run-1", "run-2"):
            _hold_lease(conn, agent, actor, run_id)
            agent_run_commands.heartbeat(conn, actor=actor, run_id=run_id)

        # WHY: hitting the durable-row ceiling must not stop a healthy worker from
        # refreshing a row it already owns, even when an operator lowers the cap
        # below the current row count. A new run evicts only runs that hold no
        # live lease (D94): when every row is such a run's, it is refused.
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 1)
        refreshed = agent_run_commands.heartbeat(conn, actor=actor, run_id="run-1")
        assert refreshed["run_id"] == "run-1"
        _assert_command_error(
            "capacity",
            lambda: agent_run_commands.heartbeat(conn, actor=actor, run_id="run-3"),
        )
        assert _runs(conn, agent["id"]) == {"run-1", "run-2"}
    finally:
        conn.close()


def test_a_new_run_at_capacity_evicts_the_oldest_runs_without_a_lease(
    tmp_path, monkeypatch
):
    """WHY (D94): athena-mcp checks every session in, and an agent never sees a
    refused check-in. Refused at the ceiling, every new session went unreported
    and the operator's card read each healthy claim as checkin_missing. A new
    run makes room from the oldest reports of runs that hold nothing, so the
    ceiling still bounds the table and a lease holder keeps its report."""
    conn = _open(tmp_path / "evict.db")
    try:
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 3)
        agent, _, actor = _actor(conn)
        for run_id in ("holding", "old", "newer"):
            agent_run_commands.heartbeat(conn, actor=actor, run_id=run_id)
        _hold_lease(conn, agent, actor, "holding")
        _seen(conn, agent["id"], "holding", "2020-01-01 00:00:00")
        _seen(conn, agent["id"], "old", "2020-01-02 00:00:00")
        _seen(conn, agent["id"], "newer", "2020-01-03 00:00:00")

        fresh = agent_run_commands.heartbeat(conn, actor=actor, run_id="fresh")
        assert fresh["reporting_state"] == agent_run_checkins.REPORTING_RECENTLY
        assert _runs(conn, agent["id"]) == {"holding", "newer", "fresh"}

        agent_run_commands.heartbeat(conn, actor=actor, run_id="fresher")
        assert _runs(conn, agent["id"]) == {"holding", "fresh", "fresher"}
        # Making room touches the check-in table only: the run's events stay.
        assert (
            conn.execute(
                "SELECT COUNT(*) AS n FROM activity WHERE verb = 'claimed'"
            ).fetchone()["n"]
            == 1
        )
    finally:
        conn.close()


def test_a_lapsed_lease_no_longer_keeps_its_runs_report(tmp_path, monkeypatch, clock):
    conn = _open(tmp_path / "lapsed.db")
    try:
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 1)
        agent, _, actor = _actor(conn)
        agent_run_commands.heartbeat(conn, actor=actor, run_id="was-holding")
        _hold_lease(conn, agent, actor, "was-holding")
        _assert_command_error(
            "capacity",
            lambda: agent_run_commands.heartbeat(conn, actor=actor, run_id="next"),
        )

        # The lease's own clock decides: once it lapses, the run holds nothing.
        clock.advance(minutes=31)
        agent_run_commands.heartbeat(conn, actor=actor, run_id="next")
        assert _runs(conn, agent["id"]) == {"next"}
    finally:
        conn.close()


class _Recording:
    """A connection that remembers every statement it is asked to run."""

    def __init__(self, inner):
        self._inner = inner
        self.statements = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def execute(self, sql, params=()):
        self.statements.append((sql, list(params)))
        return self._inner.execute(sql, params)


def test_making_room_starts_from_the_agents_leases_not_the_trail(tmp_path):
    """WHY: the runs to keep are found from the agent's own leases, each issue's
    trail read by its key. Left to itself the planner walked every issue event
    in the workspace (38 ms per new run on a three-year ledger); pinned, the
    read costs what the agent holds, whatever the trail's length."""
    conn = _open(tmp_path / "plan.db")
    try:
        agent, _, actor = _actor(conn)
        agent_run_commands.heartbeat(conn, actor=actor, run_id="one")
        _hold_lease(conn, agent, actor, "one")
        conn.execute("ANALYZE")
        recording = _Recording(conn)
        with db.transaction(conn, immediate=True):
            agent_run_checkins.evict_unleased(recording, agent_id=agent["id"], count=1)
        sql, params = next(
            (sql, params)
            for sql, params in recording.statements
            if "issue_leases" in sql
        )
        plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]
        assert any("idx_issue_leases_holder" in step for step in plan), plan
        assert any("idx_activity_target" in step for step in plan), plan
        assert not any("idx_activity_kind_id" in step for step in plan), plan
        assert not any(step.startswith("SCAN a") for step in plan), plan
    finally:
        conn.close()


def test_a_lowered_ceiling_is_restored_by_the_next_new_run(tmp_path, monkeypatch):
    conn = _open(tmp_path / "lowered.db")
    try:
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 3)
        agent, _, actor = _actor(conn)
        for index, run_id in enumerate(("a", "b", "c")):
            agent_run_commands.heartbeat(conn, actor=actor, run_id=run_id)
            _seen(conn, agent["id"], run_id, f"2020-01-0{index + 1} 00:00:00")
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 2)
        agent_run_commands.heartbeat(conn, actor=actor, run_id="d")
        assert _runs(conn, agent["id"]) == {"c", "d"}
    finally:
        conn.close()


def test_checkin_capacity_serializes_last_slot_across_tokens(tmp_path, monkeypatch):
    db_path = tmp_path / "capacity-race.db"
    setup = _open(db_path)
    try:
        monkeypatch.setattr(config, "AGENT_RUN_MAX_CHECKINS_PER_AGENT", 2)
        agent, _, actor_one = _actor(setup)
        agent_run_commands.heartbeat(setup, actor=actor_one, run_id="seed")
        _hold_lease(setup, agent, actor_one, "seed")
        token_two = tokens.create_token(
            setup,
            user_id=agent["id"],
            name="second worker",
            scopes=(tokens.ISSUE_WRITE_SCOPE,),
            commit=True,
        )
        actor_two = tokens.resolve_token(setup, token_two["token"])
        assert actor_two is not None
    finally:
        setup.close()

    barrier = threading.Barrier(2)

    def compete(actor, run_id):
        conn = db.connect(db_path)
        try:
            barrier.wait(timeout=5)
            try:
                agent_run_commands.heartbeat(conn, actor=actor, run_id=run_id)
                return "accepted"
            except agent_run_commands.AgentRunCommandError as exc:
                return exc.kind
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = (
            pool.submit(compete, actor_one, "candidate-one"),
            pool.submit(compete, actor_two, "candidate-two"),
        )
        outcomes = [future.result(timeout=10) for future in futures]

    check = db.connect(db_path)
    try:
        # WHY: the cap belongs to the agent, not a token, and BEGIN IMMEDIATE makes
        # the count, the eviction and the insert one decision across workers: the
        # second new run makes room from the first (D94), the lease-holding seed
        # keeps its row, and the table never passes its ceiling.
        assert sorted(outcomes) == ["accepted", "accepted"]
        runs = _runs(check, agent["id"])
        assert len(runs) == 2
        assert "seed" in runs

        _, _, other_actor = _actor(
            check,
            email="other@example.com",
            name="Other Agent",
        )
        assert (
            agent_run_commands.heartbeat(
                check, actor=other_actor, run_id="independent"
            )["run_id"]
            == "independent"
        )
    finally:
        check.close()


def test_recent_projection_has_exact_90_second_boundary_and_safe_identity(
    tmp_path, monkeypatch
):
    conn = _open(tmp_path / "recent.db")
    try:
        monkeypatch.setattr(config, "AGENT_RUN_STALE_SECONDS", 90)
        agent, _, actor = _actor(
            conn,
            email="fresh@example.com",
            name="Fresh Agent",
        )
        for run_id in ("age-90", "age-91", "future"):
            agent_run_commands.heartbeat(conn, actor=actor, run_id=run_id)
        times = {
            "age-90": "2026-01-01 00:00:00",
            "age-91": "2025-12-31 23:59:59",
            "future": "2026-01-01 00:02:00",
        }
        for run_id, seen_at in times.items():
            conn.execute(
                "UPDATE agent_run_checkins SET first_seen_at = ?, last_seen_at = ? "
                "WHERE agent_id = ? AND run_id = ?",
                (seen_at, seen_at, agent["id"], run_id),
            )
        conn.commit()
        now = datetime(2026, 1, 1, 0, 1, 30, tzinfo=UTC)

        age_90 = agent_run_checkins.get_checkin(
            conn, agent_id=agent["id"], run_id="age-90", now=now
        )
        age_90_fractional = agent_run_checkins.get_checkin(
            conn,
            agent_id=agent["id"],
            run_id="age-90",
            now=now.replace(microsecond=999_999),
        )
        age_91 = agent_run_checkins.get_checkin(
            conn, agent_id=agent["id"], run_id="age-91", now=now
        )
        future = agent_run_checkins.get_checkin(
            conn, agent_id=agent["id"], run_id="future", now=now
        )
        assert age_90["age_seconds"] == 90
        assert age_90["reporting_state"] == "reporting_recently"
        assert age_90_fractional["age_seconds"] == 90
        assert age_90_fractional["reporting_state"] == "stale"
        assert age_91["age_seconds"] == 91
        assert age_91["reporting_state"] == "stale"
        assert future["age_seconds"] == 0
        assert future["reporting_state"] == "reporting_recently"

        rows = agent_run_checkins.list_recent_checkins(
            conn, agent_id=agent["id"], limit=2, now=now
        )
        assert [row["run_id"] for row in rows] == ["future", "age-90"]
        assert all(row["agent_name"] == "Fresh Agent" for row in rows)
        assert all(row["agent_email"] == "fresh@example.com" for row in rows)
        assert all("last_token_id" not in row for row in rows)
        with pytest.raises(ValueError):
            agent_run_checkins.list_recent_checkins(conn, limit=0)
    finally:
        conn.close()


def test_latest_projection_uses_full_history_and_deterministic_ties(tmp_path):
    conn = _open(tmp_path / "latest.db")
    try:
        first_agent, _, first_actor = _actor(
            conn,
            email="first@example.com",
            name="First Agent",
        )
        second_agent, _, second_actor = _actor(
            conn,
            email="second@example.com",
            name="Second Agent",
        )
        for run_id in ("old-stale", "z-latest", "a-latest"):
            agent_run_commands.heartbeat(conn, actor=first_actor, run_id=run_id)
        agent_run_commands.heartbeat(conn, actor=second_actor, run_id="second-latest")
        timestamps = {
            (first_agent["id"], "old-stale"): "2025-12-31 23:00:00",
            # Equal newest timestamps deliberately prove the run-id tie-break.
            (first_agent["id"], "z-latest"): "2026-01-01 00:02:00",
            (first_agent["id"], "a-latest"): "2026-01-01 00:02:00",
            (second_agent["id"], "second-latest"): "2026-01-01 00:01:00",
        }
        for (agent_id, run_id), seen_at in timestamps.items():
            conn.execute(
                "UPDATE agent_run_checkins SET first_seen_at = ?, last_seen_at = ? "
                "WHERE agent_id = ? AND run_id = ?",
                (seen_at, seen_at, agent_id, run_id),
            )
        conn.commit()
        now = datetime(2026, 1, 1, 0, 2, 30, tzinfo=UTC)

        # The bounded history can contain only one agent; latest selection still
        # considers every retained row and returns one deterministic row per agent.
        history = agent_run_checkins.list_recent_checkins(conn, limit=1, now=now)
        assert [row["run_id"] for row in history] == ["a-latest"]
        latest = agent_run_checkins.list_latest_checkins(conn, now=now)
        assert [row["run_id"] for row in latest] == [
            "a-latest",
            "second-latest",
        ]
        assert all(row["reporting_state"] == "reporting_recently" for row in latest)
        assert all("last_token_id" not in row for row in latest)

        filtered = agent_run_checkins.list_latest_checkins(
            conn, agent_id=first_agent["id"], now=now
        )
        assert [row["run_id"] for row in filtered] == ["a-latest"]
    finally:
        conn.close()


def test_concurrent_first_heartbeats_converge_without_activity(tmp_path):
    db_path = tmp_path / "concurrent.db"
    setup = _open(db_path)
    try:
        agent, _, actor = _actor(setup)
        activity_before = setup.execute(
            "SELECT COUNT(*) AS n FROM activity"
        ).fetchone()["n"]
    finally:
        setup.close()

    barrier = threading.Barrier(2)

    def report():
        conn = db.connect(db_path)
        try:
            barrier.wait(timeout=5)
            return agent_run_commands.heartbeat(conn, actor=actor, run_id="same-run")
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [
            future.result(timeout=10)
            for future in (pool.submit(report), pool.submit(report))
        ]

    check = db.connect(db_path)
    try:
        assert len(results) == 2
        assert {result["run_id"] for result in results} == {"same-run"}
        assert (
            check.execute(
                "SELECT COUNT(*) AS n FROM agent_run_checkins "
                "WHERE agent_id = ? AND run_id = ?",
                (agent["id"], "same-run"),
            ).fetchone()["n"]
            == 1
        )
        assert (
            check.execute("SELECT COUNT(*) AS n FROM activity").fetchone()["n"]
            == activity_before
        )
    finally:
        check.close()
