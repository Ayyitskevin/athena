"""Public transports for moving an issue between projects (its placement).

An issue's placement was its project and its sprint; issues have no sprint any
more, so placement is the project. A sprint an issue still holds from an
earlier Athena is cleared by the move, as it always was.
"""

from fastapi.testclient import TestClient

from athena.aegis import issue_commands
from athena.main import create_app
from support import legacy_sprint, legacy_sprint_member, sprint_of

H1 = {"X-Athena-Actor": "1"}
H2 = {"X-Athena-Actor": "2"}


def _bootstrap(client: TestClient) -> None:
    response = client.post(
        "/users",
        json={"email": "a@example.com", "name": "A", "password": "secret"},
    )
    assert response.status_code == 201, response.text


def _project(client: TestClient, name: str, key: str) -> int:
    response = client.post("/projects", json={"name": name, "key": key}, headers=H1)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _issue(client: TestClient, project_id: int, *, status: str | None = None) -> dict:
    payload = {"title": "placed issue", "project_id": project_id}
    if status is not None:
        payload["status"] = status
    response = client.post("/issues", json=payload, headers=H1)
    assert response.status_code == 201, response.text
    return response.json()


def _get_issue(client: TestClient, issue_id: int) -> dict:
    response = client.get(f"/issues/{issue_id}", headers=H1)
    assert response.status_code == 200, response.text
    return response.json()


def _login(client: TestClient, email: str = "a@example.com") -> None:
    response = client.post("/login", data={"email": email, "password": "secret"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.cookies["athena_csrf"]


def test_patch_project_move_clears_a_kept_sprint_and_remaps_status(tmp_path):
    # WHY: a move takes the issue out of a sprint it still holds (a project's
    # export and delete rely on no sprint holding another project's issue), and
    # a status the destination lacks becomes its first.
    with TestClient(create_app(tmp_path / "project-only.db")) as client:
        _bootstrap(client)
        source = _project(client, "Source", "SRC")
        destination = _project(client, "Destination", "DST")
        added = client.post(
            f"/projects/{source}/statuses",
            json={"name": "review", "category": "doing"},
            headers=H1,
        )
        assert added.status_code == 201, added.text
        source_sprint = legacy_sprint(client, source, "Source sprint")["id"]
        issue = _issue(client, source, status="review")
        legacy_sprint_member(client, issue["id"], source_sprint)

        response = client.patch(
            f"/issues/{issue['id']}",
            json={"project_id": destination},
            headers=H1,
        )

        assert response.status_code == 200, response.text
        assert (response.json()["project_id"], response.json()["status"]) == (
            destination,
            "open",
        )
        assert "sprint_id" not in response.json()
        assert sprint_of(client, issue["id"]) is None

        # Omitting the project on a later edit leaves it alone; an explicit null
        # takes the issue out of every project.
        unchanged = client.patch(
            f"/issues/{issue['id']}", json={"priority": "high"}, headers=H1
        ).json()
        assert unchanged["project_id"] == destination
        cleared = client.patch(
            f"/issues/{issue['id']}", json={"project_id": None}, headers=H1
        ).json()
        assert (cleared["project_id"], cleared["key"]) == (None, None)


def test_bulk_moves_projects_per_best_effort_item(tmp_path):
    with TestClient(create_app(tmp_path / "bulk-move.db")) as client:
        _bootstrap(client)
        source = _project(client, "Source", "SRC")
        destination = _project(client, "Destination", "DST")
        issue = _issue(client, source)

        response = client.post(
            "/issues/bulk",
            json={"ids": [issue["id"], 9999], "project_id": destination},
            headers=H1,
        )

        assert response.status_code == 200, response.text
        assert (response.json()["updated"], response.json()["failed"]) == (1, 1)
        assert response.json()["results"][1] == {
            "id": 9999,
            "ok": False,
            "error": "no such issue",
        }
        assert _get_issue(client, issue["id"])["project_id"] == destination


def test_web_placement_form_calls_one_command(tmp_path, monkeypatch):
    # WHY: the browser is a transport adapter over the same command, and the
    # form offers projects only: there is no sprint to choose.
    with TestClient(create_app(tmp_path / "web-move.db")) as client:
        _bootstrap(client)
        source = _project(client, "Source", "SRC")
        destination = _project(client, "Destination", "DST")
        legacy_sprint(client, destination, "Destination sprint")
        issue = _issue(client, source)
        _login(client)

        page = client.get(f"/aegis/issues/{issue['id']}")
        assert page.status_code == 200
        assert f'action="/aegis/issues/{issue["id"]}/placement"' in page.text
        assert "Destination sprint" not in page.text
        assert 'name="sprint_id"' not in page.text

        real_update = issue_commands.update_issue
        calls: list[dict] = []

        def recording_update(*args, **kwargs):
            calls.append(kwargs.copy())
            return real_update(*args, **kwargs)

        monkeypatch.setattr(issue_commands, "update_issue", recording_update)
        response = client.post(
            f"/aegis/issues/{issue['id']}/placement",
            data={"project_id": str(destination)},
            follow_redirects=False,
        )

        assert response.status_code == 303, response.text
        assert len(calls) == 1
        assert calls[0]["project_id"] == destination
        assert "sprint_id" not in calls[0]
        assert _get_issue(client, issue["id"])["project_id"] == destination


def test_web_placement_hides_and_rejects_private_destinations(tmp_path):
    # WHY: the project choices must not turn the detail page or the write into
    # an existence oracle for private projects.
    with TestClient(create_app(tmp_path / "placement-privacy.db")) as client:
        _bootstrap(client)
        created_user = client.post(
            "/users",
            json={
                "email": "b@example.com",
                "name": "B",
                "password": "secret",
                "role": "member",
            },
            headers=H1,
        )
        assert created_user.status_code == 201, created_user.text
        source = _project(client, "Visible", "VIS")
        private = _project(client, "Private destination", "PRV")
        hidden = client.put(
            f"/projects/{private}/visibility",
            json={"visibility": "private"},
            headers=H1,
        )
        assert hidden.status_code == 200, hidden.text
        issue_response = client.post(
            "/issues",
            json={"title": "B owns this", "project_id": source},
            headers=H2,
        )
        assert issue_response.status_code == 201, issue_response.text
        issue = issue_response.json()
        _login(client, "b@example.com")

        page = client.get(f"/aegis/issues/{issue['id']}")
        assert page.status_code == 200
        assert "Private destination" not in page.text

        response = client.post(
            f"/aegis/issues/{issue['id']}/placement",
            data={"project_id": str(private)},
        )
        assert response.status_code == 400
        assert "No such project" in response.text
        unchanged = client.get(f"/issues/{issue['id']}", headers=H2).json()
        assert unchanged["project_id"] == source


def test_web_placement_is_refused_to_a_member_who_neither_made_nor_holds_it(tmp_path):
    # WHY: moving an issue is an edit of it, gated to its creator or assignee
    # (or an admin); the form must not let any member move someone else's work.
    with TestClient(create_app(tmp_path / "placement-gate.db")) as client:
        _bootstrap(client)
        created_user = client.post(
            "/users",
            json={
                "email": "b@example.com",
                "name": "B",
                "password": "secret",
                "role": "member",
            },
            headers=H1,
        )
        assert created_user.status_code == 201, created_user.text
        source = _project(client, "Source", "SRC")
        destination = _project(client, "Destination", "DST")
        issue = _issue(client, source)  # made by user 1, assigned to nobody
        _login(client, "b@example.com")

        denied = client.post(
            f"/aegis/issues/{issue['id']}/placement",
            data={"project_id": str(destination)},
            follow_redirects=False,
        )

        assert denied.status_code == 403
        assert _get_issue(client, issue["id"])["project_id"] == source
