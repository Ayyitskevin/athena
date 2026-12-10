"""The desk is served through one model, and the model changes nothing in it.

WHY: ``GET /desk`` had no response model, so nothing in the code declared the
shape of the most-read agent answer: the agent OpenAPI document said nothing
about it, and no reference could be built from it. It is served through
``DeskOut`` now (aegis/desk_models.py). A response model can drop a key it
does not declare (tests/response_fields.py fails the suite then), and it can
add one: a key the builder left out, serialized as null. These tests hold that
the bytes a reader gets are the bytes the desk was built as, key for key and
in order, and that the two answers the desk contains (``work.ready`` and
``office``) are served through the same models on their own routes.
"""

from datetime import UTC, datetime
import json

from fastapi.testclient import TestClient

from athena.aegis import answer_glossary, desk_api, desk_models
from athena.core import db, packet_time, tokens, users
from athena.main import create_app

H1 = {"X-Athena-Actor": "1"}
PASSWORD = "pw-long-enough"


def _pin_the_clock(monkeypatch) -> None:
    """Every read in the test at one instant: the moment it starts, so the
    leases it makes are live and every expiry's seconds come out the same."""
    now = datetime.now(UTC)
    monkeypatch.setattr(packet_time, "clock", lambda: now)


def _ordered(value) -> str:
    """JSON text that keeps key order, for a key-for-key comparison."""
    return json.dumps(value, ensure_ascii=False)


def _agent_with_work(client: TestClient) -> dict:
    """An agent with a budget, a delegated issue it claimed, and a second
    delegated issue waiting: a desk with a chair, a lease and an inbox."""
    client.post(
        "/users", json={"email": "a@e.com", "name": "Ann", "password": PASSWORD}
    )
    agent = client.post(
        "/users/onboard_agent",
        json={"email": "sol@e.com", "name": "Sol", "scopes": ["read", "issue:write"]},
        headers=H1,
    ).json()
    agent_id = agent["user"]["id"]
    budget = client.put(
        f"/users/{agent_id}/budget",
        json={"action_limit": 50, "window": "day"},
        headers=H1,
    )
    assert budget.status_code == 200, budget.text
    bearer = {"Authorization": f"Bearer {agent['token']['token']}"}
    for title in ("claimed work", "waiting work"):
        issue = client.post("/issues", json={"title": title}, headers=H1).json()
        delegated = client.post(
            f"/issues/{issue['id']}/delegate", json={"user_id": agent_id}, headers=H1
        )
        assert delegated.status_code == 201, delegated.text
        if title == "claimed work":
            etag = client.get(f"/issues/{issue['id']}", headers=bearer).headers["ETag"]
            claimed = client.post(
                f"/issues/{issue['id']}/claim", headers={**bearer, "If-Match": etag}
            )
            assert claimed.status_code in (200, 201), claimed.text
    return agent


def test_the_desk_is_served_as_it_was_built(tmp_path, monkeypatch):
    _pin_the_clock(monkeypatch)
    db_file = tmp_path / "desk.db"
    with TestClient(create_app(db_file)) as client:
        agent = _agent_with_work(client)
        raw = agent["token"]["token"]
        conn = db.connect(db_file)
        try:
            readers = {
                "agent": (
                    tokens.resolve_token(conn, raw),
                    {"Authorization": f"Bearer {raw}"},
                ),
                "admin": (users.get_user(conn, 1), H1),
            }
            for who, (actor, headers) in readers.items():
                for group in ("none", "issue"):
                    built = desk_api.read_desk(
                        lean=False, group=group, actor=actor, conn=conn
                    )
                    served = client.get(f"/desk?group={group}", headers=headers)
                    assert served.status_code == 200, served.text
                    assert _ordered(served.json()) == _ordered(
                        json.loads(_ordered(built))
                    ), (who, group)
        finally:
            conn.close()
        # The agent's desk reached the lanes the test set up.
        desk = client.get("/desk", headers={"Authorization": f"Bearer {raw}"}).json()
        assert desk["identity"]["budget"]["action_limit"] == 50
        assert desk["office"]["chair"] is not None
        assert desk["work"]["leases"]["total"] == 1
        assert desk["work"]["delegations"]["items"]


def test_a_lean_desk_is_the_full_desk_less_what_the_glossary_explains(
    tmp_path, monkeypatch
):
    _pin_the_clock(monkeypatch)
    with TestClient(create_app(tmp_path / "lean.db")) as client:
        agent = _agent_with_work(client)
        headers = {"Authorization": f"Bearer {agent['token']['token']}"}
        full = client.get("/desk", headers=headers).json()
        lean = client.get("/desk?lean=true", headers=headers)
        assert lean.status_code == 200, lean.text
        assert _ordered(lean.json()) == _ordered(answer_glossary.lean(full))


def test_the_ready_lane_and_the_office_share_the_desks_models(tmp_path):
    # The desk's ready lane is GET /desk/ready's answer, and its office is
    # GET /office's: one model each, so the two cannot be declared apart.
    lanes = desk_models.DeskOut.model_fields
    work = desk_models.WorkOut.model_fields
    assert work["ready"].annotation is desk_models.ReadyLaneOut
    assert lanes["office"].annotation is desk_models.OfficeOut
    with TestClient(create_app(tmp_path / "doc.db")) as client:
        paths = client.app.openapi()["paths"]

        def served(path: str) -> str:
            schema = paths[path]["get"]["responses"]["200"]["content"][
                "application/json"
            ]["schema"]
            return schema["$ref"].rsplit("/", 1)[1]

        assert served("/desk") == "DeskOut"
        assert served("/desk/ready") == "ReadyLaneOut"
        assert served("/office") == "OfficeOut"
