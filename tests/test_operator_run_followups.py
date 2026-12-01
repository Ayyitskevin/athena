"""What the operator specification's closing run changed (D85, D87).

In the run, a fresh seat closed its own completions every time, so nothing
reached the to-check lane of the operator who created the issues, and the
operator checked them without what CI said. And after the operator answered a
question by comment, the desk still listed it as asked of them, next move and
all, until the asker resumed.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from athena.aegis import ready_queue
from athena.core import clock, db, users
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent


def _assigned_and_held(client, agent, title):
    issue = client.post(
        "/issues",
        json={"title": title, "assignee_id": agent["user"]["id"]},
        headers=ADMIN,
    ).json()
    read = client.get(f"/issues/{issue['id']}", headers=bearer(agent))
    claimed = client.post(
        f"/issues/{issue['id']}/claim",
        json={},
        headers={**bearer(agent), "If-Match": read.headers["etag"]},
    )
    assert claimed.status_code == 201, claimed.text
    return issue, claimed.json()["generation"]


def test_a_closed_completion_stays_to_check_for_a_week(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue, generation = _assigned_and_held(client, sol, "Closed by its completer")
        done = client.post(
            f"/issues/{issue['id']}/complete",
            json={"generation": generation, "close_status": "done"},
            headers=bearer(sol),
        )
        assert done.status_code == 200, done.text
        (row,) = client.get("/desk", headers=ADMIN).json()["work"]["to_check"]["items"]
        assert row["issue"]["id"] == issue["id"] and row["closed"] is True

        conn = db.connect(db_file)
        try:
            admin = users.get_user(conn, 1)
            now = clock.now()
            soon = ready_queue.build_to_check(
                conn, actor=admin, now=now + timedelta(days=6)
            )
            later = ready_queue.build_to_check(
                conn, actor=admin, now=now + timedelta(days=8)
            )
        finally:
            conn.close()
        assert [item["issue"]["id"] for item in soon["items"]] == [issue["id"]]
        assert later["items"] == [] and later["total"] == 0

        # Reopening it with what is missing answers it: off the lane, and back
        # to the completer.
        tag = client.get(f"/issues/{issue['id']}", headers=ADMIN).headers["ETag"]
        reopened = client.patch(
            f"/issues/{issue['id']}",
            json={"status": "open"},
            headers={**ADMIN, "If-Match": tag},
        )
        assert reopened.status_code == 200, reopened.text
        assert (
            client.get("/desk", headers=ADMIN).json()["work"]["to_check"]["items"] == []
        )


def test_an_open_completion_is_unmarked(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue, generation = _assigned_and_held(client, sol, "Left open")
        client.post(
            f"/issues/{issue['id']}/complete",
            json={"generation": generation},
            headers=bearer(sol),
        )
        (row,) = client.get("/desk", headers=ADMIN).json()["work"]["to_check"]["items"]
        assert "closed" not in row


def test_an_answered_question_is_marked_and_no_longer_a_next_move(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue, generation = _assigned_and_held(client, sol, "Needs a decision")
        yielded = client.post(
            f"/issues/{issue['id']}/yield",
            json={
                "generation": generation,
                "reason": "needs_input",
                "blocking_question": "Which date format?",
                "attempted_work": "Nothing yet: this asks a question.",
                "evidence": [],
                "resume_instructions": "Read the answer, then build it.",
            },
            headers=bearer(sol),
        )
        assert yielded.status_code == 201, yielded.text

        desk = client.get("/desk", headers=ADMIN).json()
        (asked,) = desk["asks"]["questions"]["items"]
        assert asked["answered"] is False
        assert asked["next"] == {
            "tool": "comment_on_issue",
            "arguments": {"issue_id": issue["id"]},
        }
        assert (
            desk["next"][0]["why"] == f"a question asked of you on issue #{issue['id']}"
        )

        answered = client.post(
            f"/issues/{issue['id']}/comments",
            json={"body": "DD/MM/YYYY."},
            headers=ADMIN,
        )
        assert answered.status_code == 201, answered.text
        desk = client.get("/desk", headers=ADMIN).json()
        (asked,) = desk["asks"]["questions"]["items"]
        # Still open (only the asker's resume closes it), but it waits on the
        # asker now: marked, with no call to make.
        assert asked["answered"] is True and "next" not in asked
        assert all("question asked of you" not in move["why"] for move in desk["next"])
