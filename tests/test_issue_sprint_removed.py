"""Issues have no sprint: no surface reads or sets one.

The sprint attribute left with the sprint pages. Its column and table stay as
data from an earlier Athena, so an issue's row may still hold a sprint; no
read serves it, every write that names one is refused rather than ignored,
and a filter by one is refused rather than answered with every issue.
"""

from fastapi.testclient import TestClient

from athena.main import create_app
from support import legacy_sprint, legacy_sprint_member, sprint_of

H1 = {"X-Athena-Actor": "1"}


def _world(client: TestClient) -> tuple[int, dict, int]:
    """An admin, a project with a sprint kept from an earlier Athena, and an
    issue still in it."""
    assert (
        client.post(
            "/users",
            json={"email": "a@e.com", "name": "Admin", "password": "pw"},
        ).status_code
        == 201
    )
    project = client.post(
        "/projects", json={"name": "Ops", "key": "OPS"}, headers=H1
    ).json()
    sprint = legacy_sprint(client, project["id"], "Kept sprint")
    issue = client.post(
        "/issues",
        json={"title": "Still in a sprint", "project_id": project["id"]},
        headers=H1,
    ).json()
    legacy_sprint_member(client, issue["id"], sprint["id"])
    return project["id"], issue, sprint["id"]


def test_no_issue_read_serves_the_sprint(tmp_path):
    with TestClient(create_app(tmp_path / "reads.db")) as client:
        project_id, issue, sprint_id = _world(client)
        assert sprint_of(client, issue["id"]) == sprint_id  # the row keeps it
        single = client.get(f"/issues/{issue['id']}", headers=H1)
        assert single.status_code == 200
        assert "sprint_id" not in single.json()
        listed = client.get("/issues", headers=H1).json()["issues"]
        assert listed and all("sprint_id" not in row for row in listed)
        edited = client.patch(
            f"/issues/{issue['id']}", json={"priority": "high"}, headers=H1
        )
        assert edited.status_code == 200
        assert "sprint_id" not in edited.json()


def test_every_write_that_names_a_sprint_is_refused(tmp_path):
    with TestClient(create_app(tmp_path / "writes.db")) as client:
        project_id, issue, sprint_id = _world(client)
        created = client.post(
            "/issues",
            json={"title": "New", "project_id": project_id, "sprint_id": sprint_id},
            headers=H1,
        )
        assert created.status_code == 422
        for sprint in (sprint_id, None):
            patched = client.patch(
                f"/issues/{issue['id']}", json={"sprint_id": sprint}, headers=H1
            )
            assert patched.status_code == 422, patched.text
            bulk = client.post(
                "/issues/bulk",
                json={"ids": [issue["id"]], "sprint_id": sprint},
                headers=H1,
            )
            assert bulk.status_code == 422, bulk.text
        # Refused, so nothing moved.
        assert sprint_of(client, issue["id"]) == sprint_id


def test_a_filter_by_sprint_is_refused_not_widened(tmp_path):
    with TestClient(create_app(tmp_path / "filters.db")) as client:
        _world(client)
        client.post("/issues", json={"title": "Elsewhere"}, headers=H1)
        by_param = client.get("/issues?sprint=1", headers=H1)
        assert by_param.status_code == 422
        assert by_param.json()["code"] == "validation_error"
        assert "no sprint" in by_param.json()["detail"]
        by_query = client.get("/issues", params={"q": "sprint:1"}, headers=H1)
        assert by_query.status_code == 422
        assert by_query.json()["code"] == "invalid_query"
        assert by_query.json()["detail"]["atom"] == "sprint"


def test_the_browser_offers_no_sprint(tmp_path):
    with TestClient(create_app(tmp_path / "browser.db")) as client:
        project_id, issue, sprint_id = _world(client)
        login = client.post(
            "/login",
            data={"email": "a@e.com", "password": "pw"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        detail = client.get(f"/aegis/issues/{issue['id']}").text
        # The trail still reads the old event, as history does.
        assert "Kept sprint" in detail
        assert "<strong>Sprint</strong>" not in detail
        assert 'name="sprint_id"' not in detail
        for page in ("/aegis/issues", "/aegis/boards"):
            text = client.get(page).text
            assert 'name="sprint"' not in text, page
            assert "All sprints" not in text, page
        # A bookmarked list address that still names a sprint shows the list.
        bookmarked = client.get("/aegis/issues?sprint=1")
        assert bookmarked.status_code == 200
        assert "Still in a sprint" in bookmarked.text
        assert "Active sprints" not in client.get("/aegis/dashboard").text
