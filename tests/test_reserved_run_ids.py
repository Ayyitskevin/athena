"""Some run-id namespaces are the server's, and a client cannot write into one.

WHY: a client's run id was stored as sent, from the `X-Athena-Run` header. The
automation engine's ids were predictable (`automation:rule-N:event-M`), so a
client with a write scope could stamp one on its own event and have that event
read as the operator's rule firing. The engine is gone and its past runs are
still in the trail under that prefix, so the namespace stays reserved: no new
event may be filed under a run the server made.

These pin: a reserved client run id is dropped and the event is untagged, and
an ordinary client run id is kept.
"""

from fastapi.testclient import TestClient

from athena.core import db, run_context
from athena.main import create_app

H1 = {"X-Athena-Actor": "1"}


def _app(tmp_path, name="auto_reserve.db"):
    return create_app(tmp_path / name), tmp_path / name


def _bootstrap(client):
    client.post("/users", json={"email": "a@e.com", "name": "Ann"})


def test_reserved_prefix_helpers():
    assert run_context.is_reserved_run_id("automation:rule-1:event-2") is True
    assert run_context.is_reserved_run_id("automation:schedule:rule-1:slot-x") is True
    assert run_context.is_reserved_run_id("agent-run-1") is False
    assert run_context.is_reserved_run_id(None) is False


def test_client_cannot_stamp_a_reserved_run_id(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as client:
        _bootstrap(client)
        forged = "automation:rule-1:event-999"
        issue = client.post(
            "/issues",
            json={"title": "pre-stamp attempt"},
            headers={**H1, "X-Athena-Run": forged},
        ).json()
    conn = db.connect(db_file)
    row = conn.execute(
        "SELECT run_id FROM activity WHERE verb='created' AND target_id=?",
        (issue["id"],),
    ).fetchone()
    conn.close()
    # The reserved run id was dropped: the event is untagged, not filed under
    # the server's namespace where it would read as a rule firing.
    assert row["run_id"] is None


def test_ordinary_client_run_id_still_rides_through(tmp_path):
    app, db_file = _app(tmp_path)
    with TestClient(app) as client:
        _bootstrap(client)
        issue = client.post(
            "/issues",
            json={"title": "normal run"},
            headers={**H1, "X-Athena-Run": "agent-run-7"},
        ).json()
    conn = db.connect(db_file)
    row = conn.execute(
        "SELECT run_id FROM activity WHERE verb='created' AND target_id=?",
        (issue["id"],),
    ).fetchone()
    conn.close()
    assert row["run_id"] == "agent-run-7"
