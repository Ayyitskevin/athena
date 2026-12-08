"""Every read of an issue says whether its status counts as done.

WHY: a project names its own statuses, and each has a category: todo, doing or
done. The browser colours by the category. An agent reading ``GET /issues``
got ``status`` alone, so an issue that was "shipped" read as open to anyone
who did not also read the project's status list. The rows were always built
with ``status_category``; the read model did not declare it, so it was dropped
(docs/plans/reports/repo-review-2026-12-08.md, Z7). The owner chose to send
it, on 2026-12-08.

It is sent beside the issue, as ``authored_by`` is. It is derived from the
project's status list, so it is no part of the representation an issue's ETag
covers: sending it changed no tag, and a write's answer does not carry it.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from support import ADMIN, bootstrap, make_app

from athena.aegis import issue_etags, issues
from athena.core import db
from athena.mcp.client import AthenaClient


def _project_with_a_status_called_shipped(client) -> dict:
    project = client.post(
        "/projects", json={"name": "Tally", "key": "TLY"}, headers=ADMIN
    )
    assert project.status_code == 201, project.text
    added = client.post(
        f"/projects/{project.json()['id']}/statuses",
        json={"name": "shipped", "category": "done"},
        headers=ADMIN,
    )
    assert added.status_code == 201, added.text
    return project.json()


def _issue(client, project, title, **fields) -> dict:
    made = client.post(
        "/issues",
        json={"title": title, "project_id": project["id"], **fields},
        headers=ADMIN,
    )
    assert made.status_code == 201, made.text
    return made.json()


def test_a_list_a_single_read_and_the_children_all_say_done(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        project = _project_with_a_status_called_shipped(client)
        parent = _issue(client, project, "Budgets")
        child = _issue(client, project, "Warn over budget", parent_id=parent["id"])
        waiting = _issue(client, project, "Import")
        moved = client.patch(
            f"/issues/{child['id']}", json={"status": "shipped"}, headers=ADMIN
        )
        assert moved.status_code == 200, moved.text

        listed = client.get("/issues", headers=ADMIN).json()["issues"]
        by_id = {row["id"]: row for row in listed}
        assert by_id[child["id"]]["status"] == "shipped"
        assert by_id[child["id"]]["status_category"] == "done"
        assert by_id[waiting["id"]]["status_category"] == "todo"

        one = client.get(f"/issues/{child['id']}", headers=ADMIN).json()
        assert (one["status"], one["status_category"]) == ("shipped", "done")

        (under,) = client.get(f"/issues/{parent['id']}/children", headers=ADMIN).json()
        assert under["status_category"] == "done"

        # The tools an agent calls answer the same.
        client.headers.update(ADMIN)
        mcp = AthenaClient(client=client)
        assert mcp.get_issue(child["id"])["status_category"] == "done"
        (found,) = mcp.search_work("Warn over budget")["issues"]
        assert (found["id"], found["status_category"]) == (child["id"], "done")
        (subtask,) = mcp.list_subtasks(parent["id"])
        assert subtask["status_category"] == "done"


def test_an_issue_with_no_project_reads_the_built_in_categories(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        made = client.post("/issues", json={"title": "Loose end"}, headers=ADMIN)
        issue = made.json()
        assert client.get(f"/issues/{issue['id']}", headers=ADMIN).json()[
            "status_category"
        ] == ("todo")
        client.patch(f"/issues/{issue['id']}", json={"status": "done"}, headers=ADMIN)
        assert client.get(f"/issues/{issue['id']}", headers=ADMIN).json()[
            "status_category"
        ] == ("done")


def test_the_category_is_beside_the_issue_not_under_its_tag(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        project = _project_with_a_status_called_shipped(client)
        issue = _issue(client, project, "Budgets")
        read = client.get(f"/issues/{issue['id']}", headers=ADMIN)
        # A write answers the representation the tag covers, and nothing beside it.
        written = client.patch(
            f"/issues/{issue['id']}",
            json={"title": "Budgets, monthly"},
            headers={**ADMIN, "If-Match": read.headers["etag"]},
        )
        assert written.status_code == 200, written.text
        assert "status_category" not in written.json()

    conn = db.connect(db_file)
    try:
        row = issues.get_issue(conn, issue["id"])
        assert row["status_category"] == "todo"
        covered, tag = issue_etags.resource_and_etag(conn, row)
        assert "status_category" not in covered
        assert tag == written.headers["etag"]
    finally:
        conn.close()
