"""The desk is served through one model, and the model changes nothing in it.

WHY: ``GET /desk`` had no response model, so nothing in the code declared the
shape of the most-read agent answer: the agent OpenAPI document said nothing
about it, and no reference could be built from it. It is served through
``DeskOut`` now (aegis/desk_models.py). A response model can drop a key it
does not declare (tests/response_fields.py fails the suite then), and it can
add one, reorder them or coerce a value. These tests hold that the bytes a
reader gets are the bytes the route sent before it had a model: the builder's
answer, serialized as an undeclared object is, key for key and in order, on
a desk with a row in every lane the model declares field by field. And they
hold that the two answers the desk contains (``work.ready`` and ``office``)
are served through the same models on their own routes.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from pydantic import TypeAdapter
import pytest
from support import ADMIN, bearer, bootstrap, lapse_lease, make_app, onboard_agent

from athena import config
from athena.aegis import answer_glossary, desk_api, desk_models, ready_queue
from athena.core import approvals, db, tokens, users

#: How a route serialized a dict it returned with no model of its own.
_UNDECLARED = TypeAdapter(dict[str, Any])


def _sent(answer: dict[str, Any]) -> bytes:
    return _UNDECLARED.dump_json(answer)


def _ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text[:600]
    return response.json()


def _desk_with_every_row(client: TestClient, db_file, clock) -> dict[str, Any]:
    """A seat (``sol``) whose desk has a row in each lane the model declares
    field by field: its budget, notebook and last run, a worker the operator
    asked to stop, a held lease (the office chair) and a lapsed one, an
    approval it waits on (a pending request on the operator's desk), and its
    cursor. Returns the seat's onboarding answer."""
    bootstrap(client)
    sol = onboard_agent(client, scopes=("read", "issue:write", "docs:write"))
    sol_id = sol["user"]["id"]
    as_sol = TestClient(client.app, headers=bearer(sol, run="sol-run-1"))
    _ok(
        client.put(
            f"/users/{sol_id}/budget",
            json={"action_limit": 500, "window": "hour"},
            headers=ADMIN,
        )
    )

    def delegated(title: str) -> int:
        made = _ok(client.post("/issues", json={"title": title}, headers=ADMIN), 201)
        _ok(
            client.post(
                f"/issues/{made['id']}/delegate",
                json={"user_id": sol_id},
                headers=ADMIN,
            ),
            201,
        )
        return made["id"]

    def claim(issue_id: int, **body: Any) -> None:
        tag = as_sol.get(f"/issues/{issue_id}").headers["ETag"]
        _ok(
            as_sol.post(
                f"/issues/{issue_id}/claim", json=body, headers={"If-Match": tag}
            ),
            201,
        )

    claim(delegated("held"))
    lapsed = delegated("lapsed")
    claim(lapsed, lease_seconds=60)
    worker = _ok(as_sol.put("/workers/heartbeat", json={"worker_key": "w-1"}))
    _ok(client.post(f"/workers/{worker['id']}/kill", headers=ADMIN))
    _ok(
        client.put(
            f"/approvals/policies/{sol_id}",
            json={"action_kind": approvals.ACTION_ISSUE_CLOSE},
            headers=ADMIN,
        )
    )
    asked = as_sol.patch(f"/issues/{delegated('gated')}", json={"status": "done"})
    assert asked.json()["code"] == "approval_required", asked.text
    _ok(as_sol.post("/desk/notebook"), 201)
    newest = _ok(as_sol.get("/desk"))["signals"]["latest_visible_event_id"]
    _ok(as_sol.post("/desk/cursor", json={"after_id": newest - 1}))
    lapse_lease(clock, db_file, lapsed)
    return sol


@pytest.fixture
def every_row(clock, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TOKEN_RATE_LIMIT_PER_MINUTE", 0)
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        sol = _desk_with_every_row(client, db_file, clock)
        conn = db.connect(db_file)
        try:
            yield client, conn, sol
        finally:
            conn.close()


def test_the_lanes_the_model_declares_are_all_reached(every_row):
    # The comparisons below hold only for the rows the desk carried, so the
    # desk must carry one in each lane the model declares field by field.
    client, _, sol = every_row
    desk = _ok(client.get("/desk", headers=bearer(sol)))
    identity, asks, work = desk["identity"], desk["asks"], desk["work"]
    assert identity["budget"]["action_limit"] == 500
    assert identity["notebook"]["authored_by"]["id"] == sol["user"]["id"]
    assert identity["last_run"]["run_id"] == "sol-run-1"
    assert asks["worker_kill_requests"]["items"]
    assert "approvals" not in asks
    assert work["leases"]["total"] == 1 and work["leases"]["lapsed"]
    assert work["leases"]["lapsed_oldest_expires_at"] is not None
    assert work["waiting_on_operator"]["items"]
    assert desk["office"]["chair"] is not None
    assert desk["cursor"]["after_id"] > 0
    operator = _ok(client.get("/desk", headers=ADMIN))
    assert operator["asks"]["approvals"]["items"]


def test_every_desk_answer_is_sent_as_it_was_built(every_row):
    client, conn, sol = every_row
    readers = {
        "agent": (tokens.resolve_token(conn, sol["token"]["token"]), bearer(sol)),
        "operator": (users.get_user(conn, 1), ADMIN),
    }
    for who, (actor, headers) in readers.items():
        for group in ("none", "issue"):
            built = desk_api.read_desk(lean=False, group=group, actor=actor, conn=conn)
            full = client.get(f"/desk?group={group}", headers=headers)
            assert full.status_code == 200, full.text
            assert full.content == _sent(built), (who, group)
            # Lean as it was taken before the model: over the built desk.
            lean = client.get(f"/desk?group={group}&lean=true", headers=headers)
            assert lean.status_code == 200, lean.text
            assert lean.content == _sent(answer_glossary.lean(built)), (who, group)
        ready = desk_api.read_ready(
            limit=ready_queue.READY_LIMIT, actor=actor, conn=conn
        )
        assert client.get("/desk/ready", headers=headers).content == _sent(ready), who
        office = desk_api.read_office(actor=actor, conn=conn)
        assert client.get("/office", headers=headers).content == _sent(office), who


def test_the_ready_lane_and_the_office_share_the_desks_models(tmp_path):
    # The desk's ready lane is GET /desk/ready's answer, and its office is
    # GET /office's: one model each, so the two cannot be declared apart.
    lanes = desk_models.DeskOut.model_fields
    work = desk_models.WorkOut.model_fields
    assert work["ready"].annotation is desk_models.ReadyLaneOut
    assert lanes["office"].annotation is desk_models.OfficeOut
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        paths = client.app.openapi()["paths"]

        def served(path: str) -> str:
            schema = paths[path]["get"]["responses"]["200"]["content"][
                "application/json"
            ]["schema"]
            return schema["$ref"].rsplit("/", 1)[1]

        assert served("/desk") == "DeskOut"
        assert served("/desk/ready") == "ReadyLaneOut"
        assert served("/office") == "OfficeOut"
