"""An agent is offered its own work only, and the operator's page counts what lies.

An agent with the administrator role was offered every open issue it could see:
44 on one board, 34 of them given to somebody else or to nobody. The role lets
it claim those directly; the queue does not hand them out.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from athena.aegis import ready_queue, work_progress
from athena.core import db
from support import (
    PASSWORD,
    add_user,
    as_user,
    bearer,
    bootstrap,
    login,
    make_app,
    onboard_agent,
)

ADMIN = as_user(1)


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def board(tmp_path):
    """An administrator agent, and one issue each: nobody's, another's, its own
    and one delegated to it."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        agent = onboard_agent(client)
        me = agent["user"]["id"]
        ok(client.put(f"/users/{me}/role", json={"role": "admin"}, headers=ADMIN))
        other = add_user(client, "o@e.com")["id"]
        made = {}
        for name, holder in (
            ("nobody's", None),
            ("other's", other),
            ("own", me),
            ("delegated", None),
        ):
            issue = ok(client.post("/issues", json={"title": name}, headers=ADMIN), 201)
            made[name] = issue["id"]
            if holder is not None:
                url = f"/issues/{issue['id']}/assignee"
                ok(client.put(url, json={"assignee_id": holder}, headers=ADMIN))
        url = f"/issues/{made['delegated']}/contributors"
        given = client.post(url, json={"user_id": me}, headers=ADMIN)
        assert given.status_code in (200, 201), given.text
        yield client, bearer(agent), made, db_file


def _claim(client, headers, issue_id):
    tag = client.get(f"/issues/{issue_id}", headers=headers).headers["ETag"]
    return client.post(
        f"/issues/{issue_id}/claim", json={}, headers={**headers, "If-Match": tag}
    )


def test_an_administrator_agent_is_offered_its_own_and_delegated_work(board):
    client, agent, made, _ = board
    mine = {made["own"], made["delegated"]}
    lane = ok(client.get("/desk", headers=agent))["work"]["ready"]
    assert {row["issue"]["id"] for row in lane["items"]} == mine
    assert lane["total"] == 2
    atom = ok(client.get("/issues", params={"q": "is:ready"}, headers=agent))
    assert {row["id"] for row in atom["issues"]} == mine

    for _ in mine:
        lease = ok(client.post("/issues/claim-next", json={}, headers=agent))["lease"]
        assert lease["issue_id"] in mine
        body = {"generation": lease["generation"]}
        url = f"/issues/{lease['issue_id']}/complete"
        ok(client.post(url, json=body, headers=agent))
    empty = ok(client.post("/issues/claim-next", json={}, headers=agent))
    assert empty["reason"] == "nothing_ready"
    # What nobody was given is counted for it, not hidden.
    assert empty["unassigned_total"] == 1


def test_it_can_still_claim_directly_what_the_queue_does_not_offer(board):
    client, agent, made, _ = board
    for name in ("nobody's", "other's"):
        assert _claim(client, agent, made[name]).status_code == 201, name


def test_a_person_who_is_an_administrator_still_sees_all_of_it(board):
    client, _, made, _ = board
    atom = ok(client.get("/issues", params={"q": "is:ready"}, headers=ADMIN))
    assert {row["id"] for row in atom["issues"]} == set(made.values())


def test_an_actor_without_the_agent_mark_is_read_as_a_person(board):
    """Callers inside the process build an actor from an id and a role alone."""
    *_, made, db_file = board
    conn = db.connect(db_file)
    lane = ready_queue.build_ready(conn, actor={"id": 1, "role": "admin"})
    conn.close()
    assert lane["total"] == len(made)


def test_the_operators_page_counts_untouched_work_and_links_to_all_of_it(board):
    client, agent, made, db_file = board
    old = [made["nobody's"], made["other's"], made["own"]]
    conn = db.connect(db_file)
    marks = ",".join("?" * len(old))
    conn.execute(
        f"UPDATE issues SET created_at = '2026-01-02 03:04:05', last_work_at = NULL "
        f"WHERE id IN ({marks})",
        old,
    )
    # Worked on lately though filed long ago, so not untouched.
    conn.execute(
        "UPDATE issues SET created_at = '2026-01-02 03:04:05' WHERE id = ?",
        (made["delegated"],),
    )
    conn.commit()
    url = f"/issues/{made['delegated']}/comments"
    ok(client.post(url, json={"body": "still going"}, headers=agent), 201)
    ok(client.post(f"/issues/{old[0]}/archive", headers=ADMIN))

    lane = work_progress.build_progress(conn, actor={"id": 1, "role": "admin"})
    conn.close()
    lane = lane["untouched_open"]
    found = ok(client.get("/issues", params={"q": lane["query"]}, headers=ADMIN))
    assert {row["id"] for row in found["issues"]} == set(old[1:])
    assert lane["visible_total"] == 2

    login(client, "a@e.com", PASSWORD)
    page = client.get("/aegis/dashboard")
    assert "Open, no recorded work in 14 days" in page.text
    assert "/find?q=is%3Aopen%20idle%3A%3E14d%20sort%3Aidle-desc" in page.text
    listed = client.get("/find", params={"q": lane["query"]}).text
    assert "other&#39;s" in listed and "still going" not in listed


def test_the_untouched_count_seeks_the_open_idle_range(board):
    """The card is polled every ten seconds, so the count reads the old open
    issues alone and never the closed ones."""
    *_, db_file = board
    conn = db.connect(db_file)
    ran = []
    conn.set_trace_callback(ran.append)
    work_progress.build_progress(conn, actor={"id": 1, "role": "admin"})
    conn.set_trace_callback(None)
    (count,) = [sql for sql in ran if sql.startswith("SELECT COUNT(*) FROM issues i")]
    plan = [row["detail"] for row in conn.execute("EXPLAIN QUERY PLAN " + count)]
    conn.close()
    assert len(plan) == 1, plan
    # Whether the index also covers the read depends on the SQLite release.
    assert plan[0].startswith("SEARCH i USING ")
    assert "INDEX idx_issues_closed_idle (" in plan[0]
    assert "status_closed=? AND <expr><?" in plan[0]
