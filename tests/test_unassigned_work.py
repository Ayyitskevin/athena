"""An empty queue says when open work was handed to nobody.

WHY: a person files issues, starts an agent and hears "nothing is ready". An
agent may only claim what it was given, so that is right and explains nothing:
the queue looked finished when it was waiting for the operator.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from support import ADMIN, add_user, bearer, bootstrap, make_app, onboard_agent


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def world(tmp_path):
    app, _db = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        yield client, onboard_agent(client, email="worker@e.com", name="worker")


def _issue(client, title, **fields):
    return ok(
        client.post("/issues", json={"title": title, **fields}, headers=ADMIN), 201
    )


def _empty(client, agent, **body):
    answer = ok(client.post("/issues/claim-next", json=body, headers=bearer(agent)))
    assert answer["reason"] == "nothing_ready"
    return answer["unassigned_total"]


def _idle(client, agent):
    (move,) = ok(client.get("/desk", headers=bearer(agent)))["next"]
    assert move["tool"] == "wait_for_events"
    return move["why"]


def test_pickup_and_the_idle_desk_both_count_it(world):
    client, worker = world
    assert _empty(client, worker) == 0
    assert "no assignee" not in _idle(client, worker)
    _issue(client, "one")
    assert "1 open issue you can see has no assignee" in _idle(client, worker)
    _issue(client, "two")
    assert _empty(client, worker) == 2
    why = _idle(client, worker)
    assert "2 open issues you can see have no assignee" in why and "operator" in why


def test_it_counts_only_open_work_nobody_has(world):
    client, worker = world
    other = onboard_agent(client, email="other@e.com", name="other")
    person = add_user(client, "person@e.com")
    _issue(client, "assigned", assignee_id=person["id"])
    delegated = _issue(client, "delegated")
    ok(
        client.post(
            f"/issues/{delegated['id']}/delegate",
            json={"user_id": other["user"]["id"]},
            headers=ADMIN,
        ),
        201,
    )
    done = _issue(client, "done")
    ok(client.patch(f"/issues/{done['id']}", json={"status": "done"}, headers=ADMIN))
    archived = _issue(client, "archived")
    ok(client.post(f"/issues/{archived['id']}/archive", headers=ADMIN))
    # Held by the administrator without being assigned to anybody.
    held = _issue(client, "held")
    tag = client.get(f"/issues/{held['id']}", headers=ADMIN).headers["etag"]
    ok(
        client.post(f"/issues/{held['id']}/claim", headers={**ADMIN, "If-Match": tag}),
        201,
    )
    assert _empty(client, worker) == 0


def test_a_project_you_cannot_see_is_not_hinted_at(world):
    client, worker = world
    open_project = ok(
        client.post("/projects", json={"name": "Open", "key": "OPEN"}, headers=ADMIN),
        201,
    )
    hidden = ok(
        client.post(
            "/projects",
            json={"name": "Hidden", "key": "HID", "visibility": "private"},
            headers=ADMIN,
        ),
        201,
    )
    _issue(client, "seen", project_id=open_project["id"])
    _issue(client, "unseen", project_id=hidden["id"])
    assert _empty(client, worker) == 1
    assert "1 open issue you can see" in _idle(client, worker)
    # The count keeps to the scope the pickup asked about.
    _issue(client, "backlog")
    assert _empty(client, worker) == 2
    assert _empty(client, worker, project_id=open_project["id"]) == 1
