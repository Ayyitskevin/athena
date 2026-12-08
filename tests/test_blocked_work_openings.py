"""A claimed issue shows what waits on it (P5).

WHY: in the measured runs (docs/plans/archive/MEASURED_SPEC.md, P5) `delete` was built
as a marker line left in the entries file in 7 of 21 Athena runs and in none
of 8 folder runs. The issue built on it says "build it on the rewrite of the
entries file that TALLY-3 introduces"; every folder agent read that in the
shared list of issues, and an Athena seat claiming `delete` saw it only as the
title "Edit an entry" under `dependencies.blocks`. Each open issue a work
context's issue blocks now carries the opening of its body, as a ready item
does, in the full and the brief packet alike (the brief one is what a claim
answers with).
"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from athena.aegis import ready_queue
from athena.main import create_app
from athena.mcp.client import AthenaClient

H_ADMIN = {"X-Athena-Actor": "1"}
H_OUTSIDER = {"X-Athena-Actor": "2"}

EDIT_BODY = (
    "## Goal\n`tally edit ID` changes an entry in place.\n\n## Context\n"
    "Build it on the rewrite of the entries file that delete introduces."
)


@pytest.fixture
def board(tmp_path):
    app = create_app(tmp_path / "blocks.db")
    with TestClient(app) as tc:
        tc.post("/users", json={"email": "ann@e.com", "name": "Ann", "password": "pw"})
        tc.post(
            "/users",
            json={
                "email": "out@e.com",
                "name": "Out",
                "password": "pw",
                "role": "member",
            },
            headers=H_ADMIN,
        )
        tc.headers.update(H_ADMIN)
        api = AthenaClient(client=tc)
        project = tc.post("/projects", json={"name": "Tally", "key": "TLY"}).json()

        def filed(title: str, body: str = "", project_id: int = project["id"]) -> dict:
            made = tc.post(
                "/issues",
                json={"title": title, "body": body, "project_id": project_id},
            )
            assert made.status_code == 201, made.text
            return made.json()

        delete = filed("Delete an entry", "`tally delete ID` removes one entry.")
        edit = filed("Edit an entry", EDIT_BODY)
        done = filed("Report by tag", "Already shipped.")
        blank = filed("No words yet")
        for waiting in (edit, done, blank):
            api.link_issues(waiting["id"], str(delete["id"]), "blocked_by")
        closed = tc.patch(f"/issues/{done['id']}", json={"status": "done"})
        assert closed.status_code == 200, closed.text
        yield {"tc": tc, "delete": delete, "edit": edit, "done": done, "blank": blank}


def _blocks(tc, issue, *, brief: bool, headers=None) -> dict[int, dict]:
    answer = tc.get(
        f"/issues/{issue['id']}/work-context",
        params={"brief": "true" if brief else "false"},
        headers=headers,
    )
    assert answer.status_code == 200, answer.text
    return {
        item["id"]: item for item in answer.json()["dependencies"]["blocks"]["items"]
    }


@pytest.mark.parametrize("brief", [True, False], ids=["brief", "full"])
def test_an_open_issue_this_one_blocks_carries_its_opening(board, brief):
    blocks = _blocks(board["tc"], board["delete"], brief=brief)
    edit = blocks[board["edit"]["id"]]
    assert edit["opening"] == {
        "text": EDIT_BODY,
        "clipped": False,
        "next": None,
        "authored_by": {"id": 1, "is_agent": False},
    }
    # Done, it asks nothing more of this work; blank, it has nothing to say.
    assert blocks[board["done"]["id"]]["opening"] is None
    assert blocks[board["blank"]["id"]]["opening"] is None


def test_a_long_opening_is_cut_and_says_where_the_rest_is(board):
    tc = board["tc"]
    long_body = "\n".join(f"- rule {n}: " + "x" * 60 for n in range(40))
    edited = tc.patch(f"/issues/{board['edit']['id']}", json={"body": long_body})
    assert edited.status_code == 200, edited.text
    opening = _blocks(tc, board["delete"], brief=True)[board["edit"]["id"]]["opening"]
    assert opening["clipped"] is True
    assert len(opening["text"]) <= ready_queue.OPENING_MAX
    assert long_body.startswith(opening["text"])
    assert opening["next"] == {
        "tool": "get_issue",
        "arguments": {
            "issue_id": board["edit"]["id"],
            "body_offset": len(opening["text"]) + 1,
        },
    }


def test_an_issue_the_reader_may_not_see_stays_out(board):
    tc = board["tc"]
    private = tc.post("/projects", json={"name": "Private", "key": "PRV"}).json()
    made = tc.put(
        f"/projects/{private['id']}/visibility", json={"visibility": "private"}
    )
    assert made.status_code == 200, made.text
    hidden = tc.post(
        "/issues",
        json={
            "title": "secret",
            "body": "the hidden plan",
            "project_id": private["id"],
        },
    ).json()
    AthenaClient(client=tc).link_issues(
        hidden["id"], str(board["delete"]["id"]), "blocked_by"
    )

    outsider = _blocks(tc, board["delete"], brief=True, headers=H_OUTSIDER)
    assert hidden["id"] not in outsider
    admin = _blocks(tc, board["delete"], brief=True)
    assert admin[hidden["id"]]["opening"]["text"] == "the hidden plan"
