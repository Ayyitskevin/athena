"""Your own question resumes with your claim (M3 of docs/plans/archive/MEASURED_SPEC.md).

WHY: in the measured runs a question cost a seat a yield, a claim and a resume,
and 6 of the 18 refusals the seats met were that order: `claim_required` for a
resume made before the claim, and "resume the open claim handoff before
completing" for a completion made before the resume. Claiming again is the
asker's act of coming back to its answer (D91), so a claim that acquires an
issue whose open handoff the claimant itself wrote, once that handoff has been
answered, resumes it in the same transaction: the answer carries the handoff,
the replies posted since the yield and ``resumed: true``, and the trail records
the ``claim_handoff_resumed`` event an explicit resume records, by the same
account, right after its claim. "Answered" is the ready rule's: an act on the
issue by another account since the yield.

Unanswered, the question must stay with the operator: M1 gets questions to the
operator early, and a fresh session that claims the issue only to look would
otherwise withdraw one nobody has answered. So the claim acquires, the handoff
stays open on the operator's list, and the answer says ``resumed: false`` with
``waiting``: the question has no answer yet, yield again or finish without it.
Finishing (``complete_claim``) and asking again (``yield_claim``) are the
author's explicit acts, and resume it first, answered or not.

The rule is the claim command's, so REST, MCP, pickup and the browser agree.
Another account's handoff is someone else's state: it is offered as before and
resumed explicitly, and a completion under it is still refused. A renewal takes
nothing new and resumes nothing.
"""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
from mcp.server.fastmcp.exceptions import ToolError
import pytest
from support import ADMIN, bootstrap, bearer, events, make_app, onboard_agent

from athena.aegis import (
    claim_handoffs,
    issue_commands,
    lease_commands,
    leases,
    run_state,
)
from athena.core import db, users
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient

QUESTION = "Ten minutes or fifteen?"
ANSWER = "Fifteen, as the outcome says."


def ok(response, status: int = 200) -> dict:
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def board(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        terra = onboard_agent(client, email="terra@e.com", name="Terra")

        def issue(title: str) -> int:
            made = ok(client.post("/issues", json={"title": title}, headers=ADMIN), 201)
            for agent in (sol, terra):
                ok(
                    client.post(
                        f"/issues/{made['id']}/delegate",
                        json={"user_id": agent["user"]["id"]},
                        headers=ADMIN,
                    ),
                    201,
                )
            return made["id"]

        def claim(agent: dict, issue_id: int) -> dict:
            tag = client.get(f"/issues/{issue_id}", headers=bearer(agent)).headers[
                "ETag"
            ]
            return ok(
                client.post(
                    f"/issues/{issue_id}/claim",
                    headers={**bearer(agent), "If-Match": tag},
                ),
                201,
            )

        def yield_(agent: dict, issue_id: int, generation: str, reason: str) -> dict:
            return ok(
                client.post(
                    f"/issues/{issue_id}/yield",
                    json={
                        "generation": generation,
                        "reason": reason,
                        "attempted_work": "Read the outcome.",
                        "evidence": ["the outcome and the throttle disagree"],
                        "blocking_question": QUESTION,
                        "resume_instructions": "Answer in a comment.",
                    },
                    headers=bearer(agent),
                ),
                201,
            )

        def answer(issue_id: int) -> None:
            ok(
                client.post(
                    f"/issues/{issue_id}/comments", json={"body": ANSWER}, headers=ADMIN
                ),
                201,
            )

        yield {
            "app": app,
            "db": db_file,
            "client": client,
            "sol": sol,
            "terra": terra,
            "issue": issue,
            "claim": claim,
            "yield": yield_,
            "answer": answer,
        }


def _trail(db_file, issue_id: int) -> list[tuple[str, int]]:
    """The issue's lease events, oldest first: (verb, actor)."""
    verbs = ("claimed", "claim_yielded", "claim_handoff_resumed", "claim_completed")
    return [
        (row["verb"], row["actor_id"])
        for row in reversed(events(db_file, *verbs))
        if row["target_kind"] == "issue" and row["target_id"] == issue_id
    ]


def test_the_askers_pickup_resumes_its_question_with_the_answer(board):
    client, sol = board["client"], board["sol"]
    sol_id = sol["user"]["id"]
    issue_id = board["issue"]("Count the lockouts")
    first = ok(client.post("/issues/claim-next", json={}, headers=bearer(sol)))
    asked = board["yield"](sol, issue_id, first["lease"]["generation"], "needs_input")
    board["answer"](issue_id)

    picked = ok(client.post("/issues/claim-next", json={}, headers=bearer(sol)))
    assert picked["claimed"] is True and picked["issue"]["id"] == issue_id
    # The answer carries the handoff, resumed, with the reply to its question.
    assert picked["resumed"] is True and picked["open_handoff"] is None
    handoff = picked["resumed_handoff"]
    assert handoff["handoff_token"] == asked["handoff_token"]
    assert handoff["state"] == "resumed"
    assert handoff["blocking_question"] == QUESTION
    assert handoff["resumed"]["actor_id"] == sol_id
    assert handoff["resumed"]["lease_generation"] == picked["lease"]["generation"]
    assert handoff["resumed"]["note"] is None
    (reply,) = handoff["replies"]
    assert reply["excerpt"] == ANSWER and handoff["replies_total"] == 1
    assert picked["lease"]["open_claim_handoff"] is None

    # The trail: the claim, then the resume it made, by the asker.
    assert _trail(board["db"], issue_id) == [
        ("claimed", sol_id),
        ("claim_yielded", sol_id),
        ("claimed", sol_id),
        ("claim_handoff_resumed", sol_id),
    ]
    # Nothing waits to be resumed: completing takes no resume first.
    done = ok(
        client.post(
            f"/issues/{issue_id}/complete",
            json={"generation": picked["lease"]["generation"]},
            headers=bearer(sol),
        )
    )
    assert done["released"] is True
    conn = db.connect(board["db"])
    try:
        assert claim_handoffs.get_open_handoff(conn, issue_id) is None
    finally:
        conn.close()


def _open_questions(db_file) -> dict[int, dict]:
    """The operator's open questions, by issue (the attention and asks rows
    read them from here)."""
    conn = db.connect(db_file)
    try:
        rows = run_state.open_questions(conn, actor=None)["items"]
    finally:
        conn.close()
    return {row["issue"]["id"]: row for row in rows}


def test_an_unanswered_question_stays_open_when_its_asker_claims(board):
    """A session that claims its own question's issue before anyone answers
    (to look, or because it lost its context) withdraws nothing: the claim
    acquires, the question stays on the operator's lists, and the answer says
    it waits and what to do."""
    client, sol = board["client"], board["sol"]
    sol_id = sol["user"]["id"]
    issue_id = board["issue"]("Asked and not yet answered")
    taken = board["claim"](sol, issue_id)
    assert taken["resumed"] is False and taken["waiting"] is None
    asked = board["yield"](sol, issue_id, taken["generation"], "needs_input")
    first_asked = _open_questions(board["db"])[issue_id]["asked_at"]

    again = board["claim"](sol, issue_id)
    assert again["resumed"] is False and again["resumed_handoff"] is None
    assert again["waiting"] == lease_commands.UNANSWERED_WAITING
    assert again["open_claim_handoff"]["handoff_token"] == asked["handoff_token"]
    assert again["open_claim_handoff"]["state"] == "awaiting_resume"
    # Still the operator's: on the open questions, and on its desk's asks.
    assert (
        _open_questions(board["db"])[issue_id]["handoff_token"]
        == (asked["handoff_token"])
    )
    desk = ok(client.get("/desk", headers=ADMIN))
    asks = [row["issue"]["id"] for row in desk["asks"]["questions"]["items"]]
    assert issue_id in asks
    assert ("claim_handoff_resumed", sol_id) not in _trail(board["db"], issue_id)

    # A renewal resumes nothing, and says nothing new.
    renewed = ok(
        client.post(
            f"/issues/{issue_id}/claim",
            json={"generation": again["generation"]},
            headers=bearer(sol),
        ),
        201,
    )
    assert renewed["resumed"] is False and renewed["waiting"] is None

    # Yielding again asks again: the open handoff is resumed first and the
    # new one replaces it, still asked since the first time.
    replaced = board["yield"](sol, issue_id, again["generation"], "needs_input")
    question = _open_questions(board["db"])[issue_id]
    assert question["handoff_token"] == replaced["handoff_token"]
    assert question["asked_at"] == first_asked
    assert _trail(board["db"], issue_id)[-2:] == [
        ("claim_handoff_resumed", sol_id),
        ("claim_yielded", sol_id),
    ]


def test_an_answered_handoff_resumes_with_a_direct_claim(board):
    sol = board["sol"]
    issue_id = board["issue"]("Blocked on a fixture")
    taken = board["claim"](sol, issue_id)
    asked = board["yield"](sol, issue_id, taken["generation"], "blocked")
    board["answer"](issue_id)

    again = board["claim"](sol, issue_id)
    assert again["resumed"] is True and again["waiting"] is None
    assert again["open_claim_handoff"] is None
    assert again["resumed_handoff"]["handoff_token"] == asked["handoff_token"]
    assert again["resumed_handoff"]["replies"][0]["excerpt"] == ANSWER
    assert issue_id not in _open_questions(board["db"])


def test_a_pickup_of_your_own_unanswered_handoff_says_it_waits(board):
    """A capacity or blocked yield is ready again at once, so its asker's
    pickup can take it back before anyone answered: it stays open."""
    client, sol = board["client"], board["sol"]
    issue_id = board["issue"]("Handed back for capacity")
    taken = board["claim"](sol, issue_id)
    asked = board["yield"](sol, issue_id, taken["generation"], "capacity")
    picked = ok(client.post("/issues/claim-next", json={}, headers=bearer(sol)))
    assert picked["issue"]["id"] == issue_id
    assert picked["resumed"] is False and picked["resumed_handoff"] is None
    assert picked["waiting"] == lease_commands.UNANSWERED_WAITING
    assert picked["open_handoff"]["handoff_token"] == asked["handoff_token"]
    assert picked["lease"]["open_claim_handoff"]["state"] == "awaiting_resume"


def test_another_accounts_handoff_is_offered_and_resumed_explicitly(board):
    client, sol, terra = board["client"], board["sol"], board["terra"]
    issue_id = board["issue"]("Sol asks, Terra takes it over")
    taken = board["claim"](sol, issue_id)
    asked = board["yield"](sol, issue_id, taken["generation"], "needs_input")
    board["answer"](issue_id)

    picked = ok(client.post("/issues/claim-next", json={}, headers=bearer(terra)))
    assert picked["issue"]["id"] == issue_id
    assert picked["resumed"] is False and picked["resumed_handoff"] is None
    offered = picked["open_handoff"]
    assert offered["handoff_token"] == asked["handoff_token"]
    assert offered["next"]["tool"] == "resume_claim_handoff"
    assert picked["lease"]["open_claim_handoff"]["state"] == "awaiting_resume"

    generation = picked["lease"]["generation"]
    refused = client.post(
        f"/issues/{issue_id}/complete",
        json={"generation": generation},
        headers=bearer(terra),
    )
    assert refused.status_code == 409
    assert "resume the open claim handoff" in refused.json()["detail"]
    resumed = ok(
        client.post(
            f"/issues/{issue_id}/claim-handoffs/{asked['handoff_token']}/resume",
            json={"generation": generation},
            headers=bearer(terra),
        )
    )
    assert resumed["resumed"]["actor_id"] == terra["user"]["id"]


def test_the_ready_lane_offers_your_own_handoff_with_the_claim_as_its_next(board):
    client, sol, terra = board["client"], board["sol"], board["terra"]
    issue_id = board["issue"]("Yielded for capacity")
    taken = board["claim"](sol, issue_id)
    board["yield"](sol, issue_id, taken["generation"], "capacity")

    def offered(agent: dict) -> dict:
        lane = ok(client.get("/desk/ready", headers=bearer(agent)))
        (row,) = [item for item in lane["items"] if item["issue"]["id"] == issue_id]
        return row["open_handoff"]

    assert offered(sol)["next"] == {
        "tool": "claim_next_ready",
        "arguments": {},
        "hint": (
            "yours: the claim that takes this issue resumes it once it is "
            "answered; unanswered, it stays open for the operator"
        ),
    }
    assert offered(terra)["next"]["tool"] == "resume_claim_handoff"


def test_a_completion_under_your_own_unresumed_handoff_resumes_it_first(board):
    """A possession taken before this rule (the lease row written as a claim
    once did, with the handoff left open): the completion resumes the
    holder's own handoff, then completes, in one transaction."""
    sol = board["sol"]
    sol_id = sol["user"]["id"]
    issue_id = board["issue"]("Held from before the rule")
    taken = board["claim"](sol, issue_id)
    asked = board["yield"](sol, issue_id, taken["generation"], "blocked")
    conn = db.connect(board["db"])
    try:
        held = leases.upsert_lease(conn, issue_id, sol_id, 1800, commit=True)
        actor = users.get_user(conn, sol_id)
        # A renewal of that possession leaves the handoff as it stands.
        renewed = lease_commands.claim_issue(
            conn, actor=actor, issue_id=issue_id, generation=held["generation"]
        )
        assert renewed["resumed"] is False
        assert renewed["open_claim_handoff"]["handoff_token"] == asked["handoff_token"]

        done = lease_commands.complete_claim(
            conn, actor=actor, issue_id=issue_id, generation=held["generation"]
        )
        assert done["released"] is True
        resumed = claim_handoffs.get_handoff(
            conn, issue_id=issue_id, handoff_token=asked["handoff_token"]
        )
        assert resumed["state"] == "resumed"
        assert resumed["resumed"]["actor_id"] == sol_id
        assert resumed["resumed"]["lease_generation"] == held["generation"]
    finally:
        conn.close()
    assert _trail(board["db"], issue_id)[-2:] == [
        ("claim_handoff_resumed", sol_id),
        ("claim_completed", sol_id),
    ]


def test_a_completion_under_another_accounts_handoff_is_still_refused(board):
    sol, terra = board["sol"], board["terra"]
    issue_id = board["issue"]("Terra's handoff, Sol's lease")
    taken = board["claim"](terra, issue_id)
    board["yield"](terra, issue_id, taken["generation"], "blocked")
    held = board["claim"](sol, issue_id)
    conn = db.connect(board["db"])
    try:
        with pytest.raises(issue_commands.IssueCommandError, match="resume the open"):
            lease_commands.complete_claim(
                conn,
                actor=users.get_user(conn, sol["user"]["id"]),
                issue_id=issue_id,
                generation=held["generation"],
            )
        # Refused whole: the handoff is still open, the lease still held.
        assert claim_handoffs.get_open_handoff(conn, issue_id) is not None
        assert leases.get_lease(conn, issue_id)["generation"] == held["generation"]
    finally:
        conn.close()


def test_over_mcp_a_question_costs_the_asker_no_resume_and_no_refusal(board):
    """The measured loop over MCP: claim, ask, (answer), claim, complete. Four
    calls where the seat made five (the resume), and none is refused."""
    client, sol = board["client"], board["sol"]
    issue_id = board["issue"]("Asked over MCP")
    server = mcp_server.build_server(
        AthenaClient(client=TestClient(board["app"], headers=bearer(sol))),
        profile=mcp_server.PROFILES["seat"],
    )

    def call(name: str, **arguments) -> dict:
        content, _ = asyncio.run(server.call_tool(name, arguments))
        return json.loads(content[0].text)

    first = call("claim_next_ready")
    call(
        "yield_claim",
        issue_id=issue_id,
        reason="needs_input",
        blocking_question=QUESTION,
    )
    board["answer"](issue_id)
    again = call("claim_next_ready")
    assert again["issue"]["id"] == issue_id == first["issue"]["id"]
    assert again["resumed"] is True
    assert again["resumed_handoff"]["replies"][0]["excerpt"] == ANSWER
    # Its work is the issue as it stands, with the generation just taken.
    assert again["work"]["your_lease"]["generation"] == again["lease"]["generation"]
    assert "open_claim_handoff" not in again["work"]
    done = call("complete_claim", issue_id=issue_id)
    assert done["released"] is True
    assert ok(client.get(f"/issues/{issue_id}/lease", headers=ADMIN)) is None


def test_the_claim_and_the_resume_it_makes_commit_or_roll_back_together(
    board, monkeypatch
):
    sol = board["sol"]
    issue_id = board["issue"]("A resume that cannot be stored")
    taken = board["claim"](sol, issue_id)
    asked = board["yield"](sol, issue_id, taken["generation"], "blocked")
    board["answer"](issue_id)
    conn = db.connect(board["db"])
    try:
        before = _trail(board["db"], issue_id)

        def unavailable(*args, **kwargs):
            raise RuntimeError("handoff update unavailable")

        monkeypatch.setattr(
            lease_commands.claim_handoffs, "resume_handoff", unavailable
        )
        actor = users.get_user(conn, sol["user"]["id"])
        tag = board["client"].get(f"/issues/{issue_id}", headers=ADMIN).headers["ETag"]
        with pytest.raises(RuntimeError, match="handoff update unavailable"):
            lease_commands.claim_issue(
                conn, actor=actor, issue_id=issue_id, if_match=[tag]
            )
        # Neither the claim nor its resume event is left behind.
        assert leases.get_lease(conn, issue_id) is None
        open_now = claim_handoffs.get_open_handoff(conn, issue_id)
        assert open_now["handoff_token"] == asked["handoff_token"]
    finally:
        conn.close()
    assert _trail(board["db"], issue_id) == before


def test_over_mcp_the_resume_tool_is_for_another_accounts_handoff(board):
    sol, terra = board["sol"], board["terra"]
    issue_id = board["issue"]("Sol hands it to Terra")
    taken = board["claim"](sol, issue_id)
    asked = board["yield"](sol, issue_id, taken["generation"], "capacity")

    def seat(agent: dict):
        return mcp_server.build_server(
            AthenaClient(client=TestClient(board["app"], headers=bearer(agent))),
            profile=mcp_server.PROFILES["seat"],
        )

    def call(server, name: str, **arguments) -> dict:
        content, _ = asyncio.run(server.call_tool(name, arguments))
        return json.loads(content[0].text)

    terras = seat(terra)
    picked = call(terras, "claim_next_ready")
    assert picked["issue"]["id"] == issue_id and picked["resumed"] is False
    # Another account's handoff: the issue alone names it, the lease held.
    resumed = call(terras, "resume_claim_handoff", issue_id=issue_id)
    assert resumed["handoff_token"] == asked["handoff_token"]
    assert resumed["resumed"]["actor_id"] == terra["user"]["id"]
    done = call(terras, "complete_claim", issue_id=issue_id)
    assert done["released"] is True

    # Sol takes its next yield back by claiming once it is answered: nothing
    # is left to resume, and the tool says where its own handoff went.
    sols = seat(sol)
    again = board["claim"](sol, issue_id)
    board["yield"](sol, issue_id, again["generation"], "blocked")
    board["answer"](issue_id)
    mine = call(sols, "claim_next_ready")
    assert mine["resumed"] is True
    with pytest.raises(ToolError, match="a claim resumes your own"):
        call(sols, "resume_claim_handoff", issue_id=issue_id)
