"""The security surface reports every refusal it records (Z7).

WHY: security_events counts six kinds of refusal. Two were added after the
REST models were written (a throttled login, and a removed account that keeps
trying), and nothing tied the models to the list. So ``GET /security/counts``
answered four counters and dropped the other two, and ``GET /security/events``
answered 500 once one of the newer events was on the trail, because its model
allowed only the first four verbs. An operator reading refusals over REST or
through MCP's ``list_security_events`` lost the list exactly when an account
that had been removed came back.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from support import ADMIN, bootstrap, make_app

from athena.core import security_api, security_events


def _removed_account_tries_again(client) -> int:
    made = client.post(
        "/users", json={"email": "gone@e.com", "name": "Gone"}, headers=ADMIN
    )
    assert made.status_code == 201, made.text
    gone = made.json()["id"]
    removed = client.post(f"/users/{gone}/remove", headers=ADMIN)
    assert removed.status_code == 200, removed.text
    refused = client.get("/issues", headers={"X-Athena-Actor": str(gone)})
    assert refused.status_code == 403, refused.text
    return gone


def test_events_list_a_refusal_of_each_newer_kind(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        gone = _removed_account_tries_again(client)

        listed = client.get("/security/events", headers=ADMIN)
        assert listed.status_code == 200, listed.text
        (event,) = [e for e in listed.json() if e["verb"] == "removed_account_refused"]
        assert event["actor_id"] == gone and event["actor_email"] == "gone@e.com"

        narrowed = client.get(
            "/security/events?verb=removed_account_refused", headers=ADMIN
        )
        assert [e["id"] for e in narrowed.json()] == [event["id"]]
        # A throttled login is a kind of its own and may be asked for by name.
        assert (
            client.get("/security/events?verb=login_throttled", headers=ADMIN).json()
            == []
        )


def test_counts_answer_every_kind_zero_filled(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        quiet = client.get("/security/counts", headers=ADMIN).json()
        assert quiet == dict.fromkeys(security_events.SECURITY_VERBS, 0)

        _removed_account_tries_again(client)
        counts = client.get("/security/counts", headers=ADMIN).json()
        assert counts["removed_account_refused"] == 1
        assert counts["login_throttled"] == 0


def test_the_models_name_exactly_the_kinds_that_are_recorded():
    """The tie that was missing: a seventh kind fails here until both models
    name it, instead of vanishing from one answer and breaking the other."""
    verbs = set(security_events.SECURITY_VERBS)
    assert set(security_api.SecurityCountsOut.model_fields) == verbs
    listed = security_api.SecurityEventOut.model_fields["verb"].annotation
    assert set(listed.__args__) == verbs
