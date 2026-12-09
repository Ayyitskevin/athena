"""An agent's act on an issue reads its notices about it (M4, D93).

WHY: in the measured runs (docs/plans/archive/MEASURED_SPEC.md, F3) seats spent 0.63
calls per landed issue on ``list_notifications`` and ``mark_notification_read``
for notices about work they already held: the operator's comment on the issue
the seat was working, the assignment it had just acted on. A notification
exists so a seat learns of something; claiming, commenting on, yielding or
completing the issue shows it has. So those four commands mark the actor's own
unread notifications about the issue read, in the act's own transaction, which
REST and MCP share.

What it must keep:

- only the acting account's rows, only about that issue, and only those whose
  event the account can see; nothing that arrives after the act;
- only an agent account's: a person reads their inbox on a page;
- a renewal is not an act that reads: it keeps a lease alive, and the desk
  names it when a lease runs short, whether or not anything was read.
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from support import (
    ADMIN,
    add_user,
    as_user,
    bootstrap,
    client_as,
    make_app,
    mcp_server_for,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

from athena.core import db, notifications, users

PERSON = as_user(2)


def _unread(db_file: Path, user_id: int) -> dict[int, int]:
    """The account's unread notifications, as ``{issue id: how many}``."""
    with closing(db.connect(db_file)) as conn:
        return {
            int(row["target_id"]): int(row["n"])
            for row in conn.execute(
                "SELECT a.target_id, COUNT(*) AS n FROM notifications n "
                "JOIN activity a ON a.id = n.event_id "
                "WHERE n.user_id = ? AND n.read_at IS NULL "
                "AND a.target_kind = 'issue' GROUP BY a.target_id",
                (user_id,),
            )
        }


@pytest.fixture
def work(tmp_path) -> Any:
    """An agent (Sol) and a person (Pat) both watch two issues delegated to
    Sol, and the admin has commented twice on each: Sol has three unread
    notices about each issue (the delegation and two comments), Pat two."""
    app, db_file = make_app(tmp_path, "notices.db")
    with TestClient(app) as client:
        bootstrap(client)
        add_user(client, "pat@e.com", name="Pat")
        agent = onboard_agent(client, scopes=("read", "issue:write"))
        sol = client_as(app, token=agent)
        project = client.post(
            "/projects", json={"name": "Work", "key": "WRK"}, headers=ADMIN
        ).json()["id"]
        issues = []
        for title in ("held", "other"):
            issue = client.post(
                "/issues",
                json={"title": title, "project_id": project},
                headers=ADMIN,
            ).json()
            delegated = client.post(
                f"/issues/{issue['id']}/delegate",
                json={"user_id": agent["user"]["id"]},
                headers=ADMIN,
            )
            assert delegated.status_code == 201, delegated.text
            for watcher in (sol, client):
                watched = watcher.post(
                    "/watches",
                    json={"target_kind": "issue", "target_id": issue["id"]},
                    headers=PERSON if watcher is client else {},
                )
                assert watched.status_code == 204, watched.text
            issues.append(issue["id"])
        held, other = issues
        _comment_as_admin(client, held, other)
        yield {
            "app": app,
            "client": client,
            "sol": sol,
            "sol_id": agent["user"]["id"],
            "agent": agent,
            "db_file": db_file,
            "held": held,
            "other": other,
        }


def _comment_as_admin(client: TestClient, *issue_ids: int, times: int = 2) -> None:
    for issue_id in issue_ids:
        for n in range(times):
            response = client.post(
                f"/issues/{issue_id}/comments",
                json={"body": f"the operator's note {n}"},
                headers=ADMIN,
            )
            assert response.status_code == 201, response.text


def _claim(sol: TestClient, issue_id: int) -> dict:
    etag = sol.get(f"/issues/{issue_id}").headers["etag"]
    response = sol.post(
        f"/issues/{issue_id}/claim", json={}, headers={"If-Match": etag}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _yield(sol: TestClient, issue_id: int, generation: str) -> None:
    response = sol.post(
        f"/issues/{issue_id}/yield",
        json={
            "generation": generation,
            "reason": "needs_input",
            "attempted_work": "read the issue",
            "evidence": [],
            "blocking_question": "Which window, 10 or 15 minutes?",
            "resume_instructions": "Answer in a comment.",
        },
    )
    assert response.status_code == 201, response.text


def _complete(sol: TestClient, issue_id: int, generation: str) -> None:
    response = sol.post(f"/issues/{issue_id}/complete", json={"generation": generation})
    assert response.status_code == 200, response.text


def _comment(sol: TestClient, issue_id: int) -> None:
    response = sol.post(f"/issues/{issue_id}/comments", json={"body": "on it"})
    assert response.status_code == 201, response.text


def test_a_claim_reads_the_claimants_notices_about_that_issue_only(work):
    db_file, sol_id, held, other = (
        work["db_file"],
        work["sol_id"],
        work["held"],
        work["other"],
    )
    assert _unread(db_file, sol_id) == {held: 3, other: 3}

    _claim(work["sol"], held)

    # The issue claimed is read; the other issue's notices and the person's
    # notices about the same issue are untouched (the claim itself is news to
    # the person: one more).
    assert _unread(db_file, sol_id) == {other: 3}
    assert _unread(db_file, 2) == {held: 3, other: 2}


@pytest.mark.parametrize("act", ["comment", "yield", "complete"])
def test_commenting_yielding_and_completing_read_what_arrived_while_held(work, act):
    """The operator comments on the issue the seat holds: the seat's next act
    on it reads that notice, and a notice that arrives after the act stays."""
    sol, db_file, sol_id, held = (
        work["sol"],
        work["db_file"],
        work["sol_id"],
        work["held"],
    )
    lease = _claim(sol, held)
    _comment_as_admin(work["client"], held, times=1)
    assert _unread(db_file, sol_id).get(held) == 1

    if act == "comment":
        _comment(sol, held)
    elif act == "yield":
        _yield(sol, held, lease["generation"])
    else:
        _complete(sol, held, lease["generation"])

    assert held not in _unread(db_file, sol_id)
    _comment_as_admin(work["client"], held, times=1)
    assert _unread(db_file, sol_id).get(held) == 1  # newer than the act: unread
    assert _unread(db_file, sol_id).get(work["other"]) == 3


def test_a_comment_reads_notices_without_a_claim(work):
    _comment(work["sol"], work["other"])
    assert _unread(work["db_file"], work["sol_id"]) == {work["held"]: 3}


def test_a_renewal_reads_nothing(work):
    """A renewal keeps the lease alive; the desk names it when the lease runs
    short, whatever the seat has read, so it is no sign of reading."""
    sol, db_file, sol_id, held = (
        work["sol"],
        work["db_file"],
        work["sol_id"],
        work["held"],
    )
    lease = _claim(sol, held)
    _comment_as_admin(work["client"], held, times=1)

    renewed = sol.post(
        f"/issues/{held}/claim", json={"generation": lease["generation"]}
    )

    assert renewed.status_code == 201, renewed.text
    assert _unread(db_file, sol_id).get(held) == 1


def test_a_persons_comment_leaves_their_inbox_alone(work):
    """The operator reads their inbox on a page; their own comment does not
    acknowledge it for them."""
    response = work["client"].post(
        f"/issues/{work['held']}/comments", json={"body": "noted"}, headers=PERSON
    )
    assert response.status_code == 201, response.text
    assert _unread(work["db_file"], 2) == {work["held"]: 2, work["other"]: 2}


def test_a_refused_act_reads_nothing(work):
    """The acknowledgement is the act's: an act that is refused rolls it back."""
    sol, db_file, sol_id, held = (
        work["sol"],
        work["db_file"],
        work["sol_id"],
        work["held"],
    )
    _claim(sol, held)
    _comment_as_admin(work["client"], held, times=1)

    refused = sol.post(f"/issues/{held}/complete", json={"generation": "0" * 32})

    assert refused.status_code == 409, refused.text
    assert _unread(db_file, sol_id).get(held) == 1


def test_a_notice_the_actor_can_no_longer_see_stays_unread(work):
    """The rows are gated as every acknowledgement is: a notice whose event
    the actor cannot see (its project made private) is left as it was."""
    db_file, sol_id, other = work["db_file"], work["sol_id"], work["other"]
    client = work["client"]
    project = client.get(f"/issues/{other}", headers=ADMIN).json()["project_id"]
    hidden = client.put(
        f"/projects/{project}/visibility",
        json={"visibility": "private"},
        headers=ADMIN,
    )
    assert hidden.status_code == 200, hidden.text
    with closing(db.connect(db_file)) as conn:
        actor = users.get_user(conn, sol_id)
        with db.transaction(conn):
            changed = notifications.mark_target_read(
                conn, sol_id, target_kind="issue", target_id=other, actor=actor
            )
    assert changed == 0
    assert _unread(db_file, sol_id)[other] == 3


def test_the_acknowledgement_walks_the_actors_unread_rows_not_the_issues_trail(
    work,
):
    """The statement runs on every claim, comment, yield and completion an
    agent makes: it reads the actor's unread rows through their index and asks
    each row's event by its key, never the issue's history."""
    db_file, sol_id, held = work["db_file"], work["sol_id"], work["held"]
    statements: list[tuple[str, tuple]] = []

    class Recording:
        """The connection, remembering each statement it is asked to run."""

        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

        def execute(self, sql: str, params: Any = ()) -> Any:
            statements.append((sql, tuple(params)))
            return self._inner.execute(sql, params)

    with closing(db.connect(db_file)) as conn:
        actor = users.get_user(conn, sol_id)
        with db.transaction(conn):
            changed = notifications.mark_target_read(
                Recording(conn),  # type: ignore[arg-type]
                sol_id,
                target_kind="issue",
                target_id=held,
                actor=actor,
            )
        ((sql, params),) = [s for s in statements if s[0].startswith("UPDATE")]
        plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]
    assert changed == 3
    assert plan[0].startswith(
        "SEARCH notifications USING INDEX idx_notifications_unread"
    ), plan
    events = [step for step in plan if " a " in f" {step} "]
    assert events and all(
        "USING INTEGER PRIMARY KEY (rowid=?)" in step for step in events
    ), plan
    assert not [step for step in plan if step.startswith("SCAN")], plan


def test_a_seat_over_mcp_finds_its_desk_clear_of_the_work_it_claimed(work):
    """REST and MCP agree: the seat's claim_next_ready reads the notices about
    the issue it took, so its desk no longer lists them to acknowledge."""
    server = mcp_server_for(work["app"], work["agent"], run_id="notices-run")

    async def scene() -> tuple[dict, dict, dict]:
        async with mcp_sessions(server) as (session,):

            async def call(tool: str, **arguments: Any) -> dict:
                result = await session.call_tool(tool, arguments)
                assert not result.isError, result.content
                return json.loads(result.content[0].text)

            before = await call("my_desk")
            picked = await call("claim_next_ready")
            after = await call("my_desk")
            return before, picked, after

    before, picked, after = run_agents(scene())

    taken = picked["issue"]["id"]
    targets = {group["target_id"] for group in before["signals"]["notifications"]}
    assert targets == {work["held"], work["other"]}
    assert [group["target_id"] for group in after["signals"]["notifications"]] == [
        issue_id for issue_id in (work["held"], work["other"]) if issue_id != taken
    ]
    assert after["signals"]["unread_notifications"] == 3
