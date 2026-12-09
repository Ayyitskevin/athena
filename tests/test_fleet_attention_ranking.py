"""The ranked "Now" attention queue.

Where the count card tells an operator *that* something needs them, the ranking
lists *what* needs them next. These tests cover the closed signal vocabulary,
visibility, mixed time windows, and the empty-state honesty rule.
"""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from support import lapse_lease

from athena.aegis import fleet_attention
from athena.aegis.fleet_attention_api import AttentionRankItemOut
from athena.core import activity, budgets, db, security_events
from athena.main import create_app

H1 = {"X-Athena-Actor": "1"}


def _app(tmp_path, name="ranking.db"):
    return create_app(tmp_path / name), tmp_path / name


def _bootstrap(client):
    client.post("/users", json={"email": "a@e.com", "name": "Ann", "password": "pw"})


def _agent(client, email="sol@e.com", scopes=("read", "issue:write")):
    return client.post(
        "/users/onboard_agent",
        json={"email": email, "name": "Sol", "scopes": list(scopes)},
        headers=H1,
    ).json()


def _bearer(onboarded):
    return {"Authorization": f"Bearer {onboarded['token']['token']}"}


def _claimed_issue(client, agent, *, title, reporting=True):
    issue = client.post("/issues", json={"title": title}, headers=H1).json()
    client.post(
        f"/issues/{issue['id']}/delegate",
        json={"user_id": agent["user"]["id"]},
        headers=H1,
    )
    read = client.get(f"/issues/{issue['id']}", headers=_bearer(agent))
    claimed = client.post(
        f"/issues/{issue['id']}/claim",
        headers={
            **_bearer(agent),
            "If-Match": read.headers["ETag"],
            "X-Athena-Run": f"run-{issue['id']}",
        },
    )
    assert claimed.status_code in (200, 201), claimed.text
    if reporting:
        beat = client.put(
            "/agent-runs/heartbeat",
            json={"run_id": f"run-{issue['id']}"},
            headers=_bearer(agent),
        )
        assert beat.status_code == 200, beat.text
    return issue


def _heartbeat_overdue(db_file):
    """Every claim was taken long ago: past the stale threshold, so a claim that
    never checked in has missed its check-in (U7). The app has no injectable
    clock, and a test never sleeps."""
    conn = db.connect(db_file)
    # One timestamp for both rows: each statement reading the clock itself can
    # leave the lease a second newer than its `claimed` event, and the claim
    # then reads as untagged.
    (then,) = conn.execute("SELECT datetime('now', '-1 hour')").fetchone()
    conn.execute(
        "UPDATE activity SET created_at = ? "
        "WHERE verb = 'claimed' AND target_kind = 'issue'",
        (then,),
    )
    conn.execute("UPDATE issue_leases SET claimed_at = ?", (then,))
    conn.commit()
    conn.close()


def _expire_lease(clock, db_file, issue_id):
    """The app's clock passes the issue's lease expiry; the row is not written."""
    lapse_lease(clock, db_file, issue_id)


def _set_webhook_failing(db_file, webhook_id, failure_count=3, error="timeout"):
    conn = db.connect(db_file)
    conn.execute(
        "UPDATE webhooks SET failure_count = ?, last_error = ?, "
        "last_attempt_at = datetime('now') WHERE id = ?",
        (failure_count, error, webhook_id),
    )
    conn.commit()
    conn.close()


def _set_rule_failing(db_file, rule_id, error="boom"):
    conn = db.connect(db_file)
    conn.execute(
        "UPDATE automation_rules SET failure_count = ?, last_error = ?, "
        "last_error_at = datetime('now') WHERE id = ?",
        (1, error, rule_id),
    )
    conn.commit()
    conn.close()


def test_ranking_requires_authentication_and_filters_each_signal_for_the_actor(
    tmp_path,
):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        member = c.post(
            "/users",
            json={"email": "m@e.com", "name": "Mem", "password": "pw"},
            headers=H1,
        ).json()
        assert c.get("/attention/ranking").status_code == 401
        member_view = c.get(
            "/attention/ranking?signals=security_refusal",
            headers={"X-Athena-Actor": str(member["id"])},
        )
        assert member_view.status_code == 200
        assert member_view.json()["items"] == []
        assert member_view.json()["examined"] == 0
        assert c.get("/attention/ranking", headers=H1).status_code == 200


def test_empty_state_discloses_denominator(tmp_path):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        r = c.get("/attention/ranking", headers=H1)
        assert r.status_code == 200
        body = r.json()
        assert body["items"] == []
        assert body["examined"] == 0
        # The total counts considered candidates, not returned rows, so an empty
        # result is not reported as "all clear" without a disclosed denominator.
        assert body["total"] >= 0
        assert body["signals"] == sorted(fleet_attention.RANKING_SIGNALS)


def test_the_signal_vocabulary_and_the_awaiting_input_rank_are_pinned():
    # Deliberate pin: awaiting_input joined the vocabulary and is the one
    # critical signal, so a run that stopped to ask a human ranks above stale
    # claims (high) and the quiet event signals (medium).
    assert fleet_attention.RANKING_SIGNALS == (
        "awaiting_input",
        "held_report",
        "fence_overlap",
        "pending_approval",
        "claim_needs_attention",
        "open_blocker",
        "open_run_control",
        # A control that expired with no receipt, told to its sender
        # (docs/plans/archive/RECOVERY_SPEC.md, R2.1).
        "run_control_unread",
        "failing_automation_rule",
        "failing_webhook",
        "budget_exhaustion",
        "security_refusal",
    )
    critical = fleet_attention.SEVERITY_RANK["critical"]
    assert critical < fleet_attention.SEVERITY_RANK["high"]
    assert critical < fleet_attention.SEVERITY_RANK["medium"]


def test_unknown_signal_fails_closed(tmp_path):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        r = c.get(
            "/attention/ranking?signals=open_blocker,nonsense",
            headers=H1,
        )
        assert r.status_code == 422
        assert "unknown signal types" in r.json()["detail"]


def test_signal_filter_returns_only_requested_signals(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        agent = _agent(c)
        _claimed_issue(c, agent, title="urgent", reporting=False)
        _heartbeat_overdue(db_file)

        only_claims = c.get(
            "/attention/ranking?signals=claim_needs_attention",
            headers=H1,
        ).json()
        assert [item["signal"] for item in only_claims["items"]] == [
            "claim_needs_attention"
        ]
        assert only_claims["signals"] == ["claim_needs_attention"]

        only_blockers = c.get(
            "/attention/ranking?signals=open_blocker",
            headers=H1,
        ).json()
        assert only_blockers["items"] == []


def test_open_blocker_signal_surfaces_blocked_issues(tmp_path):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        blocked = c.post("/issues", json={"title": "blocked"}, headers=H1).json()
        blocker = c.post("/issues", json={"title": "blocker"}, headers=H1).json()
        c.post(
            f"/issues/{blocked['id']}/links",
            json={"target_ref": str(blocker["id"]), "relation": "blocked_by"},
            headers=H1,
        )

        ranking = c.get("/attention/ranking?signals=open_blocker", headers=H1).json()
        assert len(ranking["items"]) == 1
        item = ranking["items"][0]
        assert item["signal"] == "open_blocker"
        assert item["source_id"] == blocked["id"]
        assert "blocker" in item["reason"]
        assert item["next_action"] == "operator-link"
        assert item["examined"] == 2
        assert item["total"] == 2


def test_open_blocker_signal_does_not_leak_a_private_project(tmp_path):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        outsider = c.post(
            "/users",
            json={"email": "out@e.com", "name": "Out", "password": "pw"},
            headers=H1,
        ).json()
        project = c.post(
            "/projects",
            json={"name": "Private", "key": "PVT"},
            headers=H1,
        ).json()
        blocked = c.post(
            "/issues",
            json={"title": "hidden blocked", "project_id": project["id"]},
            headers=H1,
        ).json()
        blocker = c.post(
            "/issues",
            json={"title": "hidden blocker", "project_id": project["id"]},
            headers=H1,
        ).json()
        c.post(
            f"/issues/{blocked['id']}/links",
            json={"target_ref": str(blocker["id"]), "relation": "blocked_by"},
            headers=H1,
        )
        c.put(
            f"/projects/{project['id']}/visibility",
            json={"visibility": "private"},
            headers=H1,
        )

        outsider_view = c.get(
            "/attention/ranking?signals=open_blocker",
            headers={"X-Athena-Actor": str(outsider["id"])},
        ).json()
        assert outsider_view["items"] == []
        assert outsider_view["examined"] == 0
        assert outsider_view["total"] == 0
        assert (
            c.get("/attention/ranking?signals=open_blocker", headers=H1).json()[
                "items"
            ][0]["source_id"]
            == blocked["id"]
        )


def test_mixed_windows_affect_event_signals_not_state_signals(clock, tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        agent = _agent(c)

        # Make a claim need attention — this is standing state, not windowed.
        urgent = _claimed_issue(c, agent, title="urgent")
        _expire_lease(clock, db_file, urgent["id"])

        # Make a security refusal, then age it past the short window so the
        # windowed signal drops while the standing claim remains.
        c.post(
            "/login",
            data={"email": "a@e.com", "password": "wrong"},
            follow_redirects=False,
        )
        conn = db.connect(db_file)
        conn.execute(
            "UPDATE activity SET created_at = datetime('now', '-2 hours') "
            "WHERE verb = ? AND imported_at IS NULL",
            (security_events.VERB_LOGIN_FAILED,),
        )
        conn.commit()
        conn.close()

        short = c.get(
            "/attention/ranking?signals=claim_needs_attention,security_refusal",
            headers=H1,
            params={"window_hours": 1},
        ).json()
        assert any(item["signal"] == "claim_needs_attention" for item in short["items"])
        assert not any(item["signal"] == "security_refusal" for item in short["items"])

        # Move the clock forward so the refusal is older than the window, and
        # verify the event-counted signal drops while the standing signal stays.
        future = clock.now() + timedelta(days=2)
        future_ranking = fleet_attention.build_attention_ranking(
            db.connect(db_file),
            signals={"claim_needs_attention", "security_refusal"},
            actor={"id": 1, "role": "admin"},
            window_hours=1,
            now=future,
        )
        assert any(
            item.signal == "claim_needs_attention" for item in future_ranking["items"]
        )
        assert not any(
            item.signal == "security_refusal" for item in future_ranking["items"]
        )


def test_failing_webhooks_rank_by_severity(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        wh = c.post(
            "/webhooks",
            json={"url": "https://93.184.216.34/hook"},
            headers=H1,
        ).json()
        _set_webhook_failing(db_file, wh["id"], failure_count=5, error="timeout")

        ranking = c.get("/attention/ranking?signals=failing_webhook", headers=H1).json()
        assert len(ranking["items"]) == 1
        item = ranking["items"][0]
        assert item["signal"] == "failing_webhook"
        assert item["severity"] == "critical"
        assert item["reason"].startswith("5 consecutive failures")
        assert item["next_action"] == "operator-link"


def test_failing_automation_rule_appears(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        rule = c.post(
            "/automation/rules",
            json={
                "name": "test",
                "trigger_verb": "created",
                "action_type": "comment",
                "action_params": {"body": "hello"},
            },
            headers=H1,
        ).json()
        _set_rule_failing(db_file, rule["id"], error="bad action")

        ranking = c.get(
            "/attention/ranking?signals=failing_automation_rule", headers=H1
        ).json()
        assert len(ranking["items"]) == 1
        item = ranking["items"][0]
        assert item["signal"] == "failing_automation_rule"
        assert "bad action" in item["reason"]


def test_pending_approval_appears_and_links(tmp_path):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        agent = _agent(c)
        agent_id = agent["user"]["id"]
        c.put(
            f"/approvals/policies/{agent_id}",
            json={"action_kind": "issue.close"},
            headers=H1,
        )
        gated = c.post(
            "/issues", json={"title": "gated"}, headers=_bearer(agent)
        ).json()
        c.patch(
            f"/issues/{gated['id']}",
            json={"status": "done"},
            headers=_bearer(agent),
        )

        ranking = c.get(
            "/attention/ranking?signals=pending_approval", headers=H1
        ).json()
        assert len(ranking["items"]) == 1
        item = ranking["items"][0]
        assert item["signal"] == "pending_approval"
        assert item["source_kind"] == "approval_request"
        assert "issue.close" in item["reason"]
        assert item["next_action"] == "operator-link"


def test_budget_exhaustion_and_security_refusal_are_excluded_when_imported(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)

    conn = db.connect(db_file)
    for verb in (security_events.VERB_LOGIN_FAILED, budgets.VERB_BUDGET_EXHAUSTED):
        activity.record(
            conn,
            actor_id=1,
            verb=verb,
            target_kind="user",
            target_id=1,
            imported_at="2026-01-01 00:00:00",
            commit=True,
        )
    conn.close()

    with TestClient(app) as c:
        ranking = c.get(
            "/attention/ranking?signals=budget_exhaustion,security_refusal",
            headers=H1,
        ).json()
        assert ranking["items"] == []


def test_agent_command_authorization_degrades_to_operator_link(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        agent = _agent(c)
        _claimed_issue(c, agent, title="urgent", reporting=False)
        _heartbeat_overdue(db_file)

        # Admin (actor 1) is NOT the assignee, so an agent-command degrades to a
        # link — the slice never executes a command, and it only labels one when
        # the caller could actually perform it.
        ranking = c.get(
            "/attention/ranking?signals=claim_needs_attention", headers=H1
        ).json()
        item = ranking["items"][0]
        assert item["signal"] == "claim_needs_attention"
        assert item["next_action"] == "operator-link"
        assert item["command"] is None

        # When the caller IS the assignee, the real public boundary exposes the
        # same row as a command. Exercising only the Python projection would miss
        # an admin-only REST route that no agent could actually use.
        agent_view = c.get(
            "/attention/ranking?signals=claim_needs_attention",
            headers=_bearer(agent),
        )
        assert agent_view.status_code == 200
        agent_item = agent_view.json()["items"][0]
        assert agent_item["next_action"] == "agent-command", agent_view.text
        assert agent_item["command"] == "heartbeat_agent_run"


def test_open_run_control_visibility_and_command_authorization(tmp_path):
    app, _ = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        agent = _agent(c)
        issue = _claimed_issue(c, agent, title="controlled")
        outsider = c.post(
            "/users",
            json={"email": "out@e.com", "name": "Out", "password": "pw"},
            headers=H1,
        ).json()
        control = c.post(
            "/run-controls",
            json={
                "run_id": f"run-{issue['id']}",
                "kind": "steer",
                "payload": "report current state",
                "ttl_seconds": 600,
            },
            headers=H1,
        ).json()

        admin_item = c.get(
            "/attention/ranking?signals=open_run_control", headers=H1
        ).json()["items"][0]
        assert admin_item["source_id"] == control["id"]
        assert admin_item["next_action"] == "operator-link"
        assert admin_item["command"] is None

        agent_item = c.get(
            "/attention/ranking?signals=open_run_control",
            headers=_bearer(agent),
        ).json()["items"][0]
        assert agent_item["source_id"] == control["id"]
        assert agent_item["next_action"] == "agent-command"
        assert agent_item["command"] == "acknowledge_run_control"

        outsider_view = c.get(
            "/attention/ranking?signals=open_run_control",
            headers={"X-Athena-Actor": str(outsider["id"])},
        ).json()
        assert outsider_view["items"] == []
        assert outsider_view["examined"] == 0
        assert outsider_view["total"] == 0


def test_event_signals_cite_the_activity_event_not_the_actor(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)

    conn = db.connect(db_file)
    budget_event = activity.record(
        conn,
        actor_id=1,
        verb=budgets.VERB_BUDGET_EXHAUSTED,
        target_kind="user",
        target_id=1,
        detail="daily ceiling reached",
        commit=True,
    )
    refusal_event = activity.record(
        conn,
        actor_id=1,
        verb=security_events.VERB_SCOPE_DENIED,
        target_kind="user",
        target_id=1,
        detail="admin scope required",
        commit=True,
    )
    conn.close()

    with TestClient(app) as c:
        body = c.get(
            "/attention/ranking?signals=budget_exhaustion,security_refusal",
            headers=H1,
        ).json()
    by_signal = {item["signal"]: item for item in body["items"]}
    assert by_signal["budget_exhaustion"]["source_kind"] == "activity_event"
    assert by_signal["budget_exhaustion"]["source_id"] == budget_event["id"]
    assert by_signal["security_refusal"]["source_kind"] == "activity_event"
    assert by_signal["security_refusal"]["source_id"] == refusal_event["id"]


def test_output_vocabularies_are_closed_at_the_rest_boundary():
    valid = {
        "signal": "open_blocker",
        "severity": "high",
        "source_kind": "issue",
        "source_id": 7,
        "owner_id": 1,
        "owner_name": "Ann",
        "reason": "blocked",
        "freshness": "2026-08-28 12:00:00",
        "examined": 1,
        "total": 1,
        "next_action": "operator-link",
        "command": None,
        "link": "/aegis/issues/7",
        "source_link": "/aegis/issues/7/history",
    }
    for field, bad in (
        ("signal", "mystery"),
        ("severity", "catastrophic"),
        ("next_action", "execute-now"),
    ):
        with pytest.raises(ValidationError):
            AttentionRankItemOut.model_validate({**valid, field: bad})


def test_rollup_and_ranking_share_the_existing_attention_projection(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        blocked = c.post("/issues", json={"title": "blocked"}, headers=H1).json()
        blocker = c.post("/issues", json={"title": "blocker"}, headers=H1).json()
        c.post(
            f"/issues/{blocked['id']}/links",
            json={"target_ref": str(blocker["id"]), "relation": "blocked_by"},
            headers=H1,
        )

    conn = db.connect(db_file)
    projection = fleet_attention.build_attention(
        conn,
        actor={"id": 1, "role": "admin"},
        ranking_signals={"open_blocker"},
    )
    conn.close()
    assert projection["now"]["items"][0]["source_id"] == blocked["id"]
    assert projection["now"]["signals"] == ["open_blocker"]


def test_default_projection_captures_one_clock_for_counts_and_ranking(
    tmp_path, monkeypatch
):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)

    observed = datetime(2040, 1, 2, 3, 4, 5, tzinfo=UTC)
    calls = 0

    class FrozenClock:
        """The app's one clock as this module reads it, counted."""

        @staticmethod
        def now():
            nonlocal calls
            calls += 1
            return observed

    monkeypatch.setattr(fleet_attention, "clock", FrozenClock)
    conn = db.connect(db_file)
    projection = fleet_attention.build_attention(
        conn,
        actor={"id": 1, "role": "admin"},
        ranking_signals={"security_refusal"},
    )
    conn.close()

    assert calls == 1
    assert projection["since"] == "2040-01-01 03:04:05"
    assert projection["now"]["items"] == []


def test_ranking_sorts_by_severity_then_freshness(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        agent = _agent(c)
        # A medium-severity budget exhaustion.
        c.put(
            f"/users/{agent['user']['id']}/budget",
            json={"window": "day", "action_limit": 0},
            headers=H1,
        )
        c.post("/issues", json={"title": "over"}, headers=_bearer(agent))
        # A high-severity failing webhook.
        wh = c.post(
            "/webhooks", json={"url": "https://93.184.216.34/hook"}, headers=H1
        ).json()
        _set_webhook_failing(db_file, wh["id"], failure_count=1)

        ranking = c.get("/attention/ranking", headers=H1).json()
        signals = [item["signal"] for item in ranking["items"]]
        assert "failing_webhook" in signals
        assert "budget_exhaustion" in signals
        # High severity rows sort before medium severity rows.
        high_index = next(i for i, s in enumerate(signals) if s == "failing_webhook")
        medium_index = next(
            i for i, s in enumerate(signals) if s == "budget_exhaustion"
        )
        assert high_index < medium_index


@pytest.mark.parametrize("count", [200, 201])
def test_ranked_pending_input_is_not_output_completeness(tmp_path, count):
    app, db_file = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        conn = db.connect(db_file)
        conn.executemany(
            "INSERT INTO approval_requests "
            "(action_kind, target_kind, target_id, requested_by) "
            "VALUES ('issue.close', 'issue', ?, 1)",
            [(index + 1,) for index in range(count)],
        )
        conn.commit()
        conn.close()
        body = c.get(
            "/attention/ranking?signals=pending_approval&limit=1",
            headers=H1,
        ).json()
        assert set(body) == {
            "items",
            "examined",
            "total",
            "signals",
            "returned",
            "limit",
            "clipped",
        }
        assert body["returned"] == body["limit"] == 1
        assert body["examined"] == body["total"] == 200
        assert body["clipped"] is True
        assert body["items"][0]["source_id"] == count
        assert body["items"][0]["examined"] == body["items"][0]["total"] == 200
        assert body["items"][0]["link"] == "/admin/agents"
        c.post(
            "/login",
            data={"email": "a@e.com", "password": "pw"},
            follow_redirects=False,
        )
        html = " ".join(c.get("/aegis/dashboard?panel=fleet-attention").text.split())
        # Each row says how much was examined, and a clipped list says so and
        # that more may exist, in words (K3.3).
        assert " examined" in html
        assert "considered candidates" not in html
        assert "Showing the first " in html
        assert "examined; more may exist" in html
