"""Editing and deleting a project — the API (PATCH/DELETE) and the web edit page.

These encode the contract, not just HTTP shapes:

  * a PATCH is partial — editing only the description must not blank the name;
  * a project's name stays UNIQUE on rename (a collision with ANOTHER project is
    409), but renaming to your own current name is a no-op, not a conflict;
  * edit and delete are a WRITE, and projects are creator-only (no assignee
    exists to be a second writer) — a bystander gets 403, logged-out gets 401;
  * delete REFUSES (409) while issues still belong to the project — we never
    cascade or silently detach, so the issues must be emptied first. This mirrors
    the Mentor page-delete-on-children rule: a delete must not move data by
    surprise. The project survives the refused delete.
"""

import re

from fastapi.testclient import TestClient

from athena.aegis import projects
from athena.core import db
from athena.main import create_app
from support import legacy_sprint, legacy_sprint_member, sprint_of


def _seed_two_users(db_file):
    conn = db.connect(db_file)
    conn.execute("INSERT INTO users (email, name) VALUES (?, ?)", ("ann@e.com", "Ann"))
    conn.execute("INSERT INTO users (email, name) VALUES (?, ?)", ("bob@e.com", "Bob"))
    conn.commit()
    conn.close()


def _make_project(
    client, actor="1", name="Apollo", description="moon shots", key=None
) -> dict:
    # Default the key off the name so distinct projects get distinct keys (the key
    # is unique, like the name); callers can still pin one explicitly.
    key = key or re.sub(r"[^A-Za-z0-9]", "", name).upper()[:10]
    r = client.post(
        "/projects",
        json={"name": name, "key": key, "description": description},
        headers={"X-Athena-Actor": actor},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _make_issue(client, project_id, actor="1") -> int:
    r = client.post(
        "/issues",
        json={"title": "t", "project_id": project_id},
        headers={"X-Athena-Actor": actor},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


# --- REST API: edit -------------------------------------------------------


def test_patch_edits_name_and_description(tmp_path):
    db_file = tmp_path / "a.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        r = client.patch(
            f"/projects/{proj['id']}",
            json={"name": "Artemis", "description": "the sequel"},
            headers={"X-Athena-Actor": "1"},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Artemis"
        assert r.json()["description"] == "the sequel"
        # Persists across a fresh read.
        again = client.get(f"/projects/{proj['id']}").json()
        assert again["name"] == "Artemis"
        assert again["description"] == "the sequel"


def test_patch_is_partial_description_only_leaves_name(tmp_path):
    # WHY: a partial update must not clobber fields the client didn't send.
    db_file = tmp_path / "b.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client, name="keep me", description="old")
        r = client.patch(
            f"/projects/{proj['id']}",
            json={"description": "new"},
            headers={"X-Athena-Actor": "1"},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "keep me"  # untouched
        assert r.json()["description"] == "new"


def test_patch_rejects_empty_name(tmp_path):
    # WHY: name is NOT NULL/UNIQUE and a nameless project is meaningless — a blank
    # name is a 422 at the boundary, never written.
    db_file = tmp_path / "c.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        r = client.patch(
            f"/projects/{proj['id']}",
            json={"name": "   "},
            headers={"X-Athena-Actor": "1"},
        )
        assert r.status_code == 422


def test_patch_empty_body_is_422(tmp_path):
    # WHY: a PATCH that sends nothing to change is a client mistake, surfaced as
    # 422 rather than a silent no-op the caller might read as success.
    db_file = tmp_path / "d.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        r = client.patch(
            f"/projects/{proj['id']}", json={}, headers={"X-Athena-Actor": "1"}
        )
        assert r.status_code == 422


def test_patch_rename_onto_another_project_is_409(tmp_path):
    # WHY: name is UNIQUE — renaming onto a name another project already holds is
    # the same collision create guards against.
    db_file = tmp_path / "e.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        _make_project(client, name="Apollo")
        other = _make_project(client, name="Gemini")
        r = client.patch(
            f"/projects/{other['id']}",
            json={"name": "Apollo"},
            headers={"X-Athena-Actor": "1"},
        )
        assert r.status_code == 409


def test_patch_rename_to_own_current_name_is_allowed(tmp_path):
    # WHY: the uniqueness guard must exclude the row being edited — re-saving your
    # own name (e.g. alongside a description tweak) is not a conflict.
    db_file = tmp_path / "f.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client, name="Apollo")
        r = client.patch(
            f"/projects/{proj['id']}",
            json={"name": "Apollo", "description": "tweaked"},
            headers={"X-Athena-Actor": "1"},
        )
        assert r.status_code == 200
        assert r.json()["description"] == "tweaked"


def test_patch_unknown_project_is_404(tmp_path):
    db_file = tmp_path / "g.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        r = client.patch(
            "/projects/999", json={"name": "x"}, headers={"X-Athena-Actor": "1"}
        )
        assert r.status_code == 404


def test_patch_requires_authentication(tmp_path):
    db_file = tmp_path / "h.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        r = client.patch(f"/projects/{proj['id']}", json={"name": "x"})
        assert r.status_code == 401


def test_bystander_cannot_edit_project(tmp_path):
    # WHY (load-bearing): edit is a write, and projects are creator-only — there is
    # no assignee to be a second writer. A non-creator gets 403.
    db_file = tmp_path / "i.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client, actor="1")
        r = client.patch(
            f"/projects/{proj['id']}",
            json={"name": "hijacked"},
            headers={"X-Athena-Actor": "2"},
        )
        assert r.status_code == 403


# --- REST API: delete -----------------------------------------------------


def test_delete_empty_project(tmp_path):
    db_file = tmp_path / "j.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        r = client.delete(f"/projects/{proj['id']}", headers={"X-Athena-Actor": "1"})
        assert r.status_code == 204
        assert client.get(f"/projects/{proj['id']}").status_code == 404


def test_delete_with_issues_is_409_and_project_survives(tmp_path):
    # WHY (load-bearing): we never cascade or silently detach. A project that still
    # owns issues is refused (409) until those issues are emptied — and it must
    # still exist after the refusal.
    db_file = tmp_path / "k.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        _make_issue(client, proj["id"], actor="1")
        r = client.delete(f"/projects/{proj['id']}", headers={"X-Athena-Actor": "1"})
        assert r.status_code == 409
        assert client.get(f"/projects/{proj['id']}").status_code == 200  # survives


def _sprint_rows(db_file, project_id):
    conn = db.connect(db_file)
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM sprints WHERE project_id = ?", (project_id,)
        ).fetchone()[0]
    finally:
        conn.close()


def test_delete_takes_the_projects_sprints_with_it(tmp_path):
    # WHY: sprints.project_id is NOT NULL with no ON DELETE — a project owning any
    # sprint would trip the FK on the bare DELETE and surface as a 500. No surface
    # removes a sprint any more, so a refusal would leave the project undeletable
    # for good: the sprints go with it. While an issue is in the project the
    # delete is still refused, and the sprint stays with the project.
    db_file = tmp_path / "sprint_del.db"
    app = create_app(db_file)
    headers = {"X-Athena-Actor": "1"}
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        other = _make_project(client, name="Other", key="OTH")
        sprint = legacy_sprint(client, proj["id"], "Launch")
        legacy_sprint(client, other["id"], "Not this one")
        issue = client.post(
            "/issues",
            json={"title": "In the way", "project_id": proj["id"]},
            headers=headers,
        ).json()
        legacy_sprint_member(client, issue["id"], sprint["id"])

        refused = client.delete(f"/projects/{proj['id']}", headers=headers)
        assert refused.status_code == 409
        assert client.get(f"/projects/{proj['id']}").status_code == 200  # survives
        assert _sprint_rows(db_file, proj["id"]) == 1

        moved = client.put(
            f"/issues/{issue['id']}/project",
            json={"project_id": other["id"]},
            headers=headers,
        )
        # Leaving the project took the issue out of its sprint, so no issue is
        # left pointing at a sprint this delete removes.
        assert moved.status_code == 200, moved.text
        assert sprint_of(client, issue["id"]) is None
        assert (
            client.delete(f"/projects/{proj['id']}", headers=headers).status_code == 204
        )
        assert _sprint_rows(db_file, proj["id"]) == 0
        # Another project's sprint is not this delete's to take.
        assert _sprint_rows(db_file, other["id"]) == 1
        # The trail names the sprint that went, as a sprint's own delete did.
        conn = db.connect(db_file)
        try:
            gone = conn.execute(
                "SELECT target_id, detail, actor_id FROM activity "
                "WHERE verb = 'sprint_deleted' AND target_kind = 'sprint'"
            ).fetchall()
        finally:
            conn.close()
        assert [tuple(row) for row in gone] == [(sprint["id"], "Launch", 1)]


def test_delete_takes_an_issue_elsewhere_out_of_its_sprints(tmp_path):
    # WHY: a row from before a project move cleared the sprint can still point
    # at this project's sprint from outside it, and nothing can take it out by
    # hand any more. The sprint's delete would fail at the foreign key and
    # surface as a 500; the delete takes the issue out of the sprint instead,
    # on the trail like a move, through either transport.
    db_file = tmp_path / "stray.db"
    app = create_app(db_file)
    headers = {"X-Athena-Actor": "1"}
    with TestClient(app) as client:
        _bootstrap_first_user(client)
        rest_project = _make_project(client, actor="1", name="Rest")
        web_project = _make_project(client, actor="1", name="Web")
        strays = []
        for project in (rest_project, web_project):
            sprint = legacy_sprint(client, project["id"], "Launch")
            stray = client.post(
                "/issues", json={"title": "Stray"}, headers=headers
            ).json()
            legacy_sprint_member(client, stray["id"], sprint["id"])
            strays.append(stray)

        assert (
            client.delete(
                f"/projects/{rest_project['id']}", headers=headers
            ).status_code
            == 204
        )
        web = client.post(
            f"/aegis/projects/{web_project['id']}/delete", follow_redirects=False
        )
        assert web.status_code == 303, web.text

        conn = db.connect(db_file)
        try:
            for project, stray in zip((rest_project, web_project), strays, strict=True):
                assert _sprint_rows(db_file, project["id"]) == 0
                assert sprint_of(conn, stray["id"]) is None
                verbs = [
                    row["verb"]
                    for row in conn.execute(
                        "SELECT verb FROM activity WHERE target_kind = 'issue' "
                        "AND target_id = ? ORDER BY id",
                        (stray["id"],),
                    )
                ]
                assert verbs[-1] == "removed_from_sprint"
        finally:
            conn.close()


def test_delete_unknown_project_is_404(tmp_path):
    db_file = tmp_path / "l.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        r = client.delete("/projects/999", headers={"X-Athena-Actor": "1"})
        assert r.status_code == 404


def test_bystander_cannot_delete_project(tmp_path):
    db_file = tmp_path / "m.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client, actor="1")
        r = client.delete(f"/projects/{proj['id']}", headers={"X-Athena-Actor": "2"})
        assert r.status_code == 403
        assert client.get(f"/projects/{proj['id']}").status_code == 200


def test_delete_requires_authentication(tmp_path):
    db_file = tmp_path / "n.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _seed_two_users(db_file)
        proj = _make_project(client)
        r = client.delete(f"/projects/{proj['id']}")
        assert r.status_code == 401


# --- Web edit page --------------------------------------------------------


def _login(client, email, name):
    # The first user is the bootstrap (no actor header); later creates act as the
    # session. We always create as user 1 once the first login has run.
    client.post(
        "/users",
        json={"email": email, "name": name, "password": "secret"},
        headers={"X-Athena-Actor": "1"},
    )
    client.post("/login", data={"email": email, "password": "secret"})
    # Browser writes carry a CSRF token; echo the cookie in the header the
    # TestClient sends on every later request (see web/csrf.py).
    client.headers["X-CSRF-Token"] = client.cookies.get("athena_csrf", "")


def _bootstrap_first_user(client, email="ann@e.com", name="Ann"):
    # User 1: no actor header (creation is open until the first user exists).
    client.post("/users", json={"email": email, "name": name, "password": "secret"})
    client.post("/login", data={"email": email, "password": "secret"})
    client.headers["X-CSRF-Token"] = client.cookies.get("athena_csrf", "")


def test_web_edit_form_prefills_and_is_creator_gated(tmp_path):
    # WHY: the edit form must come up prefilled (you edit, not retype), and only
    # for the creator — a logged-out user gets 401, a bystander 403.
    db_file = tmp_path / "o.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)  # user 1 — creator
        proj = _make_project(
            client, actor="1", name="Prefilled", description="desc here"
        )

        form = client.get(f"/aegis/projects/{proj['id']}/edit")
        assert form.status_code == 200
        assert "Prefilled" in form.text
        assert "desc here" in form.text

        # logged out → 401
        client.cookies.clear()
        out = client.get(f"/aegis/projects/{proj['id']}/edit")
        assert out.status_code == 401

        # a different logged-in user → 403
        _login(client, "bob@e.com", "Bob")  # user 2 — bystander
        r = client.get(f"/aegis/projects/{proj['id']}/edit")
        assert r.status_code == 403


def test_web_edit_saves_and_redirects(tmp_path):
    db_file = tmp_path / "p.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)
        proj = _make_project(client, actor="1")
        r = client.post(
            f"/aegis/projects/{proj['id']}/edit",
            data={"name": "Renamed", "key": "REN", "description": "new words"},
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert r.headers["location"] == "/aegis/projects"
        again = client.get(f"/projects/{proj['id']}").json()
        assert again["name"] == "Renamed"
        assert again["description"] == "new words"


def test_web_edit_rejects_empty_name(tmp_path):
    db_file = tmp_path / "q.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)
        proj = _make_project(client, actor="1")
        r = client.post(
            f"/aegis/projects/{proj['id']}/edit",
            data={"name": "   ", "description": "x"},
        )
        assert r.status_code == 400


def test_web_delete_empty_project_redirects(tmp_path):
    db_file = tmp_path / "r.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)
        proj = _make_project(client, actor="1")
        r = client.post(f"/aegis/projects/{proj['id']}/delete", follow_redirects=False)
        assert r.status_code == 303
        assert client.get(f"/projects/{proj['id']}").status_code == 404


def test_web_delete_with_issues_is_409_and_survives(tmp_path):
    # WHY: the web delete obeys the same no-cascade rule as the API — a project
    # with issues is refused, not silently emptied.
    db_file = tmp_path / "s.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)
        proj = _make_project(client, actor="1")
        _make_issue(client, proj["id"], actor="1")
        r = client.post(f"/aegis/projects/{proj['id']}/delete")
        assert r.status_code == 409
        assert client.get(f"/projects/{proj['id']}").status_code == 200


def test_web_delete_takes_the_projects_sprints_with_it(tmp_path):
    # WHY: the web delete had drifted from its REST twin — it only checked issues, so a
    # project owning a sprint (but no issues) tripped the sprint FK on the bare DELETE and
    # 500'd, leaving it undeletable from the UI. Both go through the one command now.
    db_file = tmp_path / "web_sprint.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)
        proj = _make_project(client, actor="1")
        legacy_sprint(client, proj["id"], "Launch")

        r = client.post(f"/aegis/projects/{proj['id']}/delete", follow_redirects=False)
        assert r.status_code == 303, r.text
        assert client.get(f"/projects/{proj['id']}").status_code == 404
        assert _sprint_rows(db_file, proj["id"]) == 0


def test_web_bystander_cannot_delete(tmp_path):
    db_file = tmp_path / "t.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)  # user 1 — creator
        proj = _make_project(client, actor="1")
        _login(client, "bob@e.com", "Bob")  # user 2 — bystander (current session)
        r = client.post(f"/aegis/projects/{proj['id']}/delete")
        assert r.status_code == 403
        assert client.get(f"/projects/{proj['id']}").status_code == 200


def test_web_list_shows_edit_link_only_to_creator(tmp_path):
    # WHY: the Edit affordance is creator-only in the UI, matching the route's 403.
    db_file = tmp_path / "u.db"
    app = create_app(db_file)
    with TestClient(app) as client:
        _bootstrap_first_user(client)  # user 1 — creator
        proj = _make_project(client, actor="1")
        edit_href = f"/aegis/projects/{proj['id']}/edit"

        creator_view = client.get("/aegis/projects").text
        assert edit_href in creator_view

        _login(client, "bob@e.com", "Bob")  # user 2 — not the creator
        bystander_view = client.get("/aegis/projects").text
        assert edit_href not in bystander_view


# --- unit: data layer precondition ----------------------------------------


def test_update_project_partial_leaves_unsent_fields(tmp_path):
    db_file = tmp_path / "v.db"
    app = create_app(db_file)
    with TestClient(app):  # runs migrations
        conn = db.connect(db_file)
        conn.execute("INSERT INTO users (email, name) VALUES ('z@e.com', 'Z')")
        conn.commit()
        proj = projects.create_project(
            conn, name="Orig", key="ORIG", created_by=1, description="d", commit=True
        )
        updated = projects.update_project(
            conn, proj["id"], description="d2", commit=True
        )
        assert updated["name"] == "Orig"  # untouched
        assert updated["description"] == "d2"
        conn.close()
