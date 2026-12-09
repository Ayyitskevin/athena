"""The issue list's sprint filter respects visibility.

Filtering by a private project's sprint must answer someone who can't see that
project exactly as filtering by an unknown sprint does — while the creator keeps
full sight.
"""

from fastapi.testclient import TestClient

from athena.core import db
from athena.main import create_app
from support import legacy_sprint

H_ADMIN = {"X-Athena-Actor": "1"}
H_CREATOR = {"X-Athena-Actor": "2"}
H_OUTSIDER = {"X-Athena-Actor": "3"}


def _bootstrap(client):
    client.post(
        "/users",
        json={"email": "admin@e.com", "name": "Admin", "password": "pw"},
        headers=H_ADMIN,
    )
    client.post(
        "/users",
        json={
            "email": "c@e.com",
            "name": "Creator",
            "password": "pw",
            "role": "member",
        },
        headers=H_ADMIN,
    )
    client.post(
        "/users",
        json={
            "email": "o@e.com",
            "name": "Outsider",
            "password": "pw",
            "role": "member",
        },
        headers=H_ADMIN,
    )


def _private_project(client, db_file):
    pp = client.post(
        "/projects", json={"name": "Secret", "key": "SEC"}, headers=H_CREATOR
    ).json()["id"]
    conn = db.connect(db_file)
    conn.execute("UPDATE projects SET visibility = 'private' WHERE id = ?", (pp,))
    conn.commit()
    return conn, pp


def test_issue_sprint_filter_does_not_become_a_private_sprint_oracle(tmp_path):
    # WHY: MCP now exposes the existing issue sprint filter. Filtering by a hidden
    # sprint must look exactly like filtering by an unknown id to an outsider.
    db_file = tmp_path / "sprint_filter.db"
    with TestClient(create_app(db_file)) as client:
        _bootstrap(client)
        _, pp = _private_project(client, db_file)
        sid = legacy_sprint(client, pp, "Secret Sprint")["id"]
        issue = client.post(
            "/issues",
            json={"title": "Hidden sprint issue", "project_id": pp},
            headers=H_CREATOR,
        ).json()
        client.patch(
            f"/issues/{issue['id']}",
            json={"sprint_id": sid},
            headers=H_CREATOR,
        )

        outsider = client.get("/issues", params={"sprint": sid}, headers=H_OUTSIDER)
        unknown = client.get("/issues", params={"sprint": 999999}, headers=H_OUTSIDER)
        anonymous = client.get("/issues", params={"sprint": sid})
        assert (
            outsider.status_code == unknown.status_code == anonymous.status_code == 200
        )
        empty = {"issues": [], "next_cursor": None, "has_more": False}
        assert outsider.json() == unknown.json() == anonymous.json() == empty
        assert [
            row["id"]
            for row in client.get(
                "/issues", params={"sprint": sid}, headers=H_CREATOR
            ).json()["issues"]
        ] == [issue["id"]]
