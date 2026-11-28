"""An ask reaches the one it is for (docs/plans/CONVERSATION_SPEC.md).

WHY: a mock run put three agents that had never seen Athena in front of one
operator. The work went well and the conversation did not. An agent asked its
question as a comment ("@Kevin ... I will not start until you answer") and the
attention card showed nothing asked. A seat that asked properly read the
operator's answer only by opening the full work context. And an outcome whose
every sub-issue was done stayed open, with nothing on its owner's desk. Each
is held here by the answer an agent actually gets.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from support import (
    ADMIN,
    bearer,
    bootstrap,
    make_app,
    mcp_server_for,
    onboard_agent,
)

from athena.aegis import comment_commands, fleet_attention
from athena.core import db, users
from athena.mcp import server as mcp_server


def _ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def _issue(client, title, *agents, **fields):
    row = _ok(
        client.post("/issues", json={"title": title, **fields}, headers=ADMIN), 201
    )
    for agent in agents:
        _ok(
            client.post(
                f"/issues/{row['id']}/delegate",
                json={"user_id": agent["user"]["id"]},
                headers=ADMIN,
            ),
            201,
        )
    return row


def _claim(client, agent, issue_id):
    tag = client.get(f"/issues/{issue_id}", headers=bearer(agent)).headers["etag"]
    return _ok(
        client.post(
            f"/issues/{issue_id}/claim", headers={**bearer(agent), "If-Match": tag}
        ),
        201,
    )


def _ask(client, agent, issue_id, generation, question="Which rounding?"):
    return _ok(
        client.post(
            f"/issues/{issue_id}/yield",
            json={
                "generation": generation,
                "reason": "needs_input",
                "attempted_work": "Read the specification.",
                "evidence": ["notes"],
                "blocking_question": question,
                "resume_instructions": "Apply the answer and add a test.",
            },
            headers=bearer(agent),
        ),
        201,
    )


def _comment(client, issue_id, body, headers=ADMIN):
    return _ok(
        client.post(
            f"/issues/{issue_id}/comments", json={"body": body}, headers=headers
        ),
        201,
    )


def _desk(client, agent):
    return _ok(client.get("/desk", headers=bearer(agent)))


def _moves(desk):
    return [(move["tool"], move["why"]) for move in desk["next"]]


# ── Q1: a question reaches the operator ─────────────────────────────────────


def test_an_agents_comment_that_addresses_a_person_names_the_call_that_asks(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client, name="Kevin Lee")
        sol = onboard_agent(client)
        terra = onboard_agent(client, email="terra@e.com", name="Terra")
        work = _issue(client, "format_price supports JPY", sol)

        # Not holding the issue: only a holder can yield, so the call is the claim.
        asked = _comment(
            client, work["id"], "@Kevin how should 1250 print?", headers=bearer(sol)
        )
        assert asked["body"] == "@Kevin how should 1250 print?"
        assert asked["next"]["tool"] == "claim_issue"
        assert asked["next"]["arguments"] == {"issue_id": work["id"]}
        assert asked["next"]["hint"].startswith(comment_commands.ASK_HINT)

        # Holding it: the call is the yield, with what the answer already knows.
        lease = _claim(client, sol, work["id"])
        for body in ("@kevin and one more thing", "[[user:1]] and another"):
            held = _comment(client, work["id"], body, headers=bearer(sol))
            assert held["next"]["tool"] == "yield_claim"
            assert held["next"]["arguments"] == {
                "issue_id": work["id"],
                "generation": lease["generation"],
                "reason": "needs_input",
            }

        # Nothing else is an ask: a note to nobody, another agent addressed, an
        # address inside a word, and a person's own comment.
        for body in (
            "format_price done, 9 tests pass.",
            "@Terra over to you",
            f"[[user:{terra['user']['id']}]] over to you",
            "mail kevin@shop.test about it",
        ):
            assert "next" not in _comment(client, work["id"], body, headers=bearer(sol))
        assert "next" not in _comment(client, work["id"], "@Kevin noted")

        # A read of the comment is the comment: `next` belongs to the write.
        read = _ok(client.get(f"/issues/{work['id']}/comments/{asked['id']}"))
        assert "next" not in read


def test_the_server_says_how_to_ask_where_a_fresh_agent_reads(tmp_path):
    instructions = mcp_server.SERVER_INSTRUCTIONS
    assert "Asking: to ask a person something you need answered" in instructions
    assert "blocking_question" in instructions and "a comment does" in instructions
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        seat = mcp_server_for(app, onboard_agent(client), run_id="q1")

        def described(name):
            return mcp_server.sdk_tool(seat, name).description

        assert described("yield_claim").startswith("Ask a person (reason needs_input")
        # Q7.1: the ceiling is in the words an agent reads, not only the schema.
        assert "25 at most" in described("wait_for_events")


# ── Q5: the answer travels with the question ────────────────────────────────


def test_pickup_carries_the_question_and_the_operators_answer(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client, name="Kevin")
        sol = onboard_agent(client)
        work = _issue(client, "format_price supports GBP", sol)
        lease = _claim(client, sol, work["id"])
        handoff = _ask(client, sol, work["id"], lease["generation"])

        # Asked and unanswered: it waits on the operator, and nothing is ready.
        desk = _desk(client, sol)
        (question,) = desk["work"]["waiting_on_operator"]["items"]
        assert question["answered"] is False
        assert desk["work"]["ready"]["items"] == []
        assert not any("has an answer" in why for _tool, why in _moves(desk))

        answer = _comment(client, work["id"], "Symbol first, like USD.")

        # Answered: the desk says so first, and the ready lane holds the question
        # with the reply beside it.
        desk = _desk(client, sol)
        (question,) = desk["work"]["waiting_on_operator"]["items"]
        assert question["answered"] is True
        assert _moves(desk)[0] == (
            "get_issue_work_context",
            f"your question on issue #{work['id']} has an answer",
        )
        (ready,) = desk["work"]["ready"]["items"]
        offered = ready["open_handoff"]
        assert offered["handoff_token"] == handoff["handoff_token"]
        assert offered["blocking_question"] == "Which rounding?"
        assert offered["authored_by"] == {"id": sol["user"]["id"], "is_agent": True}
        (reply,) = offered["replies"]
        assert reply["comment_id"] == answer["id"]
        assert reply["excerpt"] == "Symbol first, like USD."
        assert reply["authored_by"] == {"id": 1, "is_agent": False}
        assert offered["replies_total"] == 1

        # The pickup answers with the same handoff: the answer is read with the
        # claim, not fetched after it.
        taken = _ok(client.post("/issues/claim-next", json={}, headers=bearer(sol)))
        assert taken["issue"]["id"] == work["id"]
        assert taken["open_handoff"]["blocking_question"] == "Which rounding?"
        assert taken["open_handoff"]["replies"][0]["excerpt"] == (
            "Symbol first, like USD."
        )
        assert taken["open_handoff"]["next"]["tool"] == "resume_claim_handoff"


def test_an_unanswered_handoff_is_offered_without_reply_fields(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        terra = onboard_agent(client, email="terra@e.com", name="Terra")
        work = _issue(client, "handed back", sol, terra)
        lease = _claim(client, sol, work["id"])
        _ok(
            client.post(
                f"/issues/{work['id']}/yield",
                json={
                    "generation": lease["generation"],
                    "reason": "blocked",
                    "attempted_work": "Tried the build.",
                    "evidence": ["log"],
                    "blocking_question": "Is the registry up?",
                    "resume_instructions": "Retry the build.",
                },
                headers=bearer(sol),
            ),
            201,
        )
        (ready,) = _desk(client, terra)["work"]["ready"]["items"]
        offered = ready["open_handoff"]
        assert offered["blocking_question"] == "Is the registry up?"
        assert "replies" not in offered and "replies_total" not in offered


def test_another_agents_answer_counts_for_the_asker_and_not_for_the_operator(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        cora = onboard_agent(client, email="cora@e.com", name="Cora")
        work = _issue(client, "slice", sol, cora)
        lease = _claim(client, sol, work["id"])
        _ask(client, sol, work["id"], lease["generation"])
        _comment(client, work["id"], "Use half-even.", headers=bearer(cora))

        # The asker's desk follows the ready rule: any other account answers.
        (question,) = _desk(client, sol)["work"]["waiting_on_operator"]["items"]
        assert question["answered"] is True
        # The operator's count keeps its own rule (U7): an agent's comment does
        # not read a question to the operator as answered.
        conn = db.connect(db_file)
        try:
            attention = fleet_attention.needs_you(conn, actor=users.get_user(conn, 1))
        finally:
            conn.close()
        waiting = next(
            signal
            for signal in attention["signals"]
            if signal["key"] == "open_questions"
        )
        assert waiting["count"] == 1


# ── Q4: a finished outcome is offered for closing ───────────────────────────


def test_an_outcome_with_every_sub_issue_done_is_on_its_owners_desk(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        cora = onboard_agent(client, email="cora@e.com", name="Cora")
        sol = onboard_agent(client)

        def make(title, **fields):
            return _ok(
                client.post(
                    "/issues", json={"title": title, **fields}, headers=bearer(cora)
                ),
                201,
            )

        def close(issue_id, headers=ADMIN):
            _ok(
                client.patch(
                    f"/issues/{issue_id}", json={"status": "done"}, headers=headers
                )
            )

        outcome = make("Prices are consistent")
        first = make("format_price", parent_id=outcome["id"])
        second = make("apply_discount", parent_id=outcome["id"])
        abandoned = make("old idea", parent_id=outcome["id"])
        childless = make("No slices yet")
        assert childless["id"]

        def lane(agent=cora):
            return _desk(client, agent)["work"]["sub_issues_done"]

        # Present and empty, like every lane (A13); a childless issue is not it.
        assert lane()["items"] == [] and lane()["total"] == 0
        close(first["id"])
        assert lane()["items"] == []

        # The last open sub-issue closes; an archived one counts for nothing.
        _ok(client.post(f"/issues/{abandoned['id']}/archive", headers=ADMIN))
        close(second["id"])
        desk = _desk(client, cora)
        (row,) = desk["work"]["sub_issues_done"]["items"]
        assert row["issue"]["id"] == outcome["id"]
        assert row["issue"]["title"] == "Prices are consistent"
        assert row["issue"]["authored_by"] == {
            "id": cora["user"]["id"],
            "is_agent": True,
        }
        assert set(row) == {"issue"}  # the fact, not a count of the sub-issues
        assert (
            "get_issue_work_context",
            f"every sub-issue of issue #{outcome['id']} is done; check it and close it",
        ) in _moves(desk)

        # It is its owner's to close: an account that neither created it nor is
        # assigned it reads nothing, and the assignee reads it too.
        assert lane(sol)["items"] == []
        _ok(
            client.put(
                f"/issues/{outcome['id']}/assignee",
                json={"assignee_id": sol["user"]["id"]},
                headers=ADMIN,
            )
        )
        assert [r["issue"]["id"] for r in lane(sol)["items"]] == [outcome["id"]]

        # Closed, it is offered to nobody; reopening a sub-issue withdraws it.
        close(outcome["id"])
        assert lane()["items"] == [] and lane(sol)["items"] == []
        _ok(
            client.patch(
                f"/issues/{outcome['id']}", json={"status": "open"}, headers=ADMIN
            )
        )
        assert [r["issue"]["id"] for r in lane()["items"]] == [outcome["id"]]
        _ok(
            client.patch(
                f"/issues/{second['id']}", json={"status": "open"}, headers=ADMIN
            )
        )
        assert lane()["items"] == []
