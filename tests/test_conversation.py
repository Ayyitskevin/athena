"""An ask reaches the one it is for (docs/plans/archive/CONVERSATION_SPEC.md).

WHY: a mock run put three agents that had never seen Athena in front of one
operator. The work went well and the conversation did not. An agent asked its
question as a comment ("@Kevin ... I will not start until you answer") and the
attention card showed nothing asked. A seat that asked properly read the
operator's answer only by opening the full work context. And an outcome whose
every sub-issue was done stayed open, with nothing on its owner's desk. Each
is held here by the answer an agent actually gets.
"""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient
from support import (
    ADMIN,
    bearer,
    bootstrap,
    make_app,
    login,
    mcp_server_for,
    onboard_agent,
)

from athena.aegis import comment_commands, fleet_attention
from athena import middleware
from athena.core import approval_commands, db, users
from athena.mcp import client as mcp_client
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient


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

        assert described("yield_claim").startswith("Ask a person: reason needs_input")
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
        (ready,) = desk["work"]["ready"]["items"]
        # The move is the claim that resumes it, with the tag the lane shows:
        # no read in between (the measured seats read the work context here,
        # 6.5 to 9.5 KB, and the claim then answered with the work again).
        move = desk["next"][0]
        assert move["tool"] == "claim_issue"
        assert move["arguments"] == {
            "issue_id": work["id"],
            "if_match": ready["issue_etag"],
        }
        assert move["why"].startswith(
            f"your question on issue #{work['id']} has an answer: this claim"
        )
        offered = ready["open_handoff"]
        assert offered["handoff_token"] == handoff["handoff_token"]
        assert offered["blocking_question"] == "Which rounding?"
        assert offered["authored_by"] == {"id": sol["user"]["id"], "is_agent": True}
        (reply,) = offered["replies"]
        assert reply["comment_id"] == answer["id"]
        assert reply["excerpt"] == "Symbol first, like USD."
        assert reply["authored_by"] == {"id": 1, "is_agent": False}
        assert offered["replies_total"] == 1

        # On the answerer's desk the question, still open until Sol comes
        # back, is marked answered and says what was answered: a check-in
        # that starts with no memory of the last opened the thread for that.
        (asked,) = _ok(client.get("/desk", headers=ADMIN))["asks"]["questions"]["items"]
        assert asked["answered"] is True and "next" not in asked
        (said,) = asked["replies"]
        assert said["comment_id"] == answer["id"]
        assert said["excerpt"] == "Symbol first, like USD."
        assert said["authored_by"] == {"id": 1, "is_agent": False}
        assert asked["replies_total"] == 1

        # Sol's own question: the lane names the claim as its next move, and
        # no resume follows it (D91).
        assert offered["next"]["tool"] == "claim_next_ready"
        # The pickup answers with the same handoff, resumed by the claim: the
        # answer is read with the claim, not fetched after it.
        taken = _ok(client.post("/issues/claim-next", json={}, headers=bearer(sol)))
        assert taken["issue"]["id"] == work["id"]
        assert taken["open_handoff"] is None and taken["resumed"] is True
        resumed = taken["resumed_handoff"]
        assert resumed["handoff_token"] == handoff["handoff_token"]
        assert resumed["blocking_question"] == "Which rounding?"
        assert resumed["replies"][0]["excerpt"] == "Symbol first, like USD."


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


# ── Q2: a steer reaches a working agent ─────────────────────────────────────

ASKED = "x-athena-asked"


def _steer(client, run_id, payload="Also list the currencies in the README."):
    return _ok(
        client.post(
            "/run-controls",
            json={"run_id": run_id, "kind": "steer", "payload": payload},
            headers=ADMIN,
        ),
        201,
    )


def test_a_control_for_your_run_rides_on_your_next_answer(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        terra = onboard_agent(client, email="terra@e.com", name="Terra")
        run = bearer(sol, run="sol-run-1")
        work = _issue(client, "format_price supports JPY", sol)
        claimed = client.post(
            f"/issues/{work['id']}/claim",
            headers={
                **run,
                "If-Match": client.get(f"/issues/{work['id']}", headers=run).headers[
                    "etag"
                ],
            },
        )
        assert claimed.status_code == 201 and ASKED not in claimed.headers

        control = _steer(client, "sol-run-1")

        # Any answer to that run says so: a read, a write, even a refusal.
        expected = f"run_control={control['id']}; kind=steer; total=1"
        assert client.get("/issues", headers=run).headers[ASKED] == expected
        commented = client.post(
            f"/issues/{work['id']}/comments", json={"body": "halfway"}, headers=run
        )
        assert commented.status_code == 201 and commented.headers[ASKED] == expected
        missing = client.get("/issues/999999", headers=run)
        assert missing.status_code == 404 and missing.headers[ASKED] == expected

        # Nobody else is told: the same agent under no run or another run, a
        # different agent naming that run id, and the operator.
        for other in (
            bearer(sol),
            bearer(sol, run="sol-run-2"),
            bearer(terra, run="sol-run-1"),
            ADMIN,
        ):
            assert ASKED not in client.get("/issues", headers=other).headers

        # Acknowledging is reading: it answers the operator's text, and the
        # notice stops with it.
        read = _ok(
            client.post(f"/run-controls/{control['id']}/acknowledge", headers=run)
        )
        assert read["payload"] == "Also list the currencies in the README."
        assert ASKED not in client.get("/issues", headers=run).headers


def test_a_claim_is_not_completed_over_an_unread_control(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        run = bearer(sol, run="sol-run-1")
        work = _issue(client, "format_price supports JPY", sol)
        tag = client.get(f"/issues/{work['id']}", headers=run).headers["etag"]
        lease = _ok(
            client.post(
                f"/issues/{work['id']}/claim", headers={**run, "If-Match": tag}
            ),
            201,
        )
        control = _steer(client, "sol-run-1")

        def complete(headers=run):
            return client.post(
                f"/issues/{work['id']}/complete",
                json={"generation": lease["generation"]},
                headers=headers,
            )

        refused = complete()
        assert refused.status_code == 409, refused.text
        body = refused.json()
        assert body["code"] == "run_control_unanswered"
        assert body["run_control"] == {"id": control["id"], "kind": "steer"}
        assert "The lease is kept" in body["detail"]
        # Refused whole: the lease is still the agent's.
        held = _ok(client.get(f"/issues/{work['id']}/lease", headers=run))
        assert held["active"] is True and held["generation"] == lease["generation"]

        _ok(client.post(f"/run-controls/{control['id']}/acknowledge", headers=run))
        assert _ok(complete())["released"] is True


def test_what_owes_nothing_to_an_unread_control(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        run = bearer(sol, run="sol-run-1")

        def held(title):
            work = _issue(client, title, sol)
            tag = client.get(f"/issues/{work['id']}", headers=run).headers["etag"]
            lease = _ok(
                client.post(
                    f"/issues/{work['id']}/claim", headers={**run, "If-Match": tag}
                ),
                201,
            )
            return work, lease

        first, first_lease = held("first")
        second, second_lease = held("second")
        third, third_lease = held("third")
        _steer(client, "sol-run-1")

        # A completion under another run of the same agent: the control was
        # not sent to it.
        other = client.post(
            f"/issues/{first['id']}/complete",
            json={"generation": first_lease["generation"]},
            headers=bearer(sol, run="sol-run-2"),
        )
        assert _ok(other)["released"] is True
        # An administrator's release of the agent's lease.
        released = client.post(
            f"/issues/{second['id']}/complete",
            json={"generation": second_lease["generation"]},
            headers=ADMIN,
        )
        assert _ok(released)["released"] is True
        # A lapsed row: clearing it is not completing live work.
        conn = db.connect(db_file)
        try:
            conn.execute(
                "UPDATE issue_leases SET expires_at = '2000-01-01 00:00:00' "
                "WHERE issue_id = ?",
                (third["id"],),
            )
            conn.commit()
        finally:
            conn.close()
        cleared = client.post(
            f"/issues/{third['id']}/complete",
            json={"generation": third_lease["generation"]},
            headers=run,
        )
        assert _ok(cleared)["lapsed"] is True


def test_the_mcp_answer_names_the_control_and_the_call_that_reads_it(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        seat = AthenaClient(
            client=TestClient(app, headers=bearer(sol)), run_id="sol-run-1"
        )
        made = seat.create_issue(title="bind the run")
        assert "_asked" not in made
        control = _steer(client, "sol-run-1")

        read = seat.get_issue(made["id"])
        assert read["_asked"] == {
            "run_control": {"id": control["id"], "kind": "steer"},
            "total": 1,
            "next": {
                "tool": "acknowledge_run_control",
                "arguments": {"control_id": control["id"]},
                "hint": (
                    "the operator sent this run a steer. Acknowledging returns "
                    "its text: read it before you continue or complete"
                ),
            },
        }
        # The call it names answers the operator's text, and the notice ends.
        acknowledged = seat.acknowledge_run_control(
            **read["_asked"]["next"]["arguments"]
        )
        assert acknowledged["payload"] == "Also list the currencies in the README."
        assert "_asked" not in acknowledged
        assert "_asked" not in seat.get_issue(made["id"])


def test_a_header_in_another_shape_is_ignored_not_guessed_at():
    for value in (None, "", "run_control=7", "run_control=x; kind=steer; total=1"):
        assert (
            mcp_client.asked_of({} if value is None else {"X-Athena-Asked": value})
            is None
        )
    assert mcp_client.asked_of(
        {"X-Athena-Asked": "run_control=7; kind=request_cancel; total=2"}
    ) == {
        "run_control": {"id": 7, "kind": "request_cancel"},
        "total": 2,
        "next": {
            "tool": "acknowledge_run_control",
            "arguments": {"control_id": 7},
            "hint": mcp_client.ASKED_HINT.format(kind="request cancel"),
        },
    }


# ── Q3: "not yet" is an answer an operator can give ─────────────────────────


def _gated_close(client, title="format_price supports JPY"):
    """Sol, gated on closing, and an issue it may close."""
    sol = onboard_agent(client)
    _ok(
        client.put(
            f"/approvals/policies/{sol['user']['id']}",
            json={"action_kind": "issue.close"},
            headers=ADMIN,
        )
    )
    work = _issue(client, title, sol)
    _ok(
        client.put(
            f"/issues/{work['id']}/assignee",
            json={"assignee_id": sol["user"]["id"]},
            headers=ADMIN,
        )
    )
    return sol, work


def _close(client, agent, issue_id, key=None):
    headers = bearer(agent)
    if key is not None:
        headers["Idempotency-Key"] = key
    return client.patch(f"/issues/{issue_id}", json={"status": "done"}, headers=headers)


def _decide(client, request_id, decision, note=None):
    return client.post(
        f"/approvals/{request_id}/decision",
        json={"decision": decision, "note": note},
        headers=ADMIN,
    )


def test_a_request_sent_back_is_read_once_and_then_asked_again(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)

        asked = _close(client, sol, work["id"], key="close-1")
        assert asked.status_code == 202, asked.text
        first = asked.json()["approval"]

        note = "Add the currencies to the README first."
        sent_back = _ok(_decide(client, first["id"], "send_back", note))
        assert sent_back["state"] == "rejected" and sent_back["ask_again"] is True
        assert sent_back["decision_note"] == note and sent_back["consumed_at"] is None

        # The next attempt reads the note: an answer, under its own code, with
        # nothing applied. The same key runs again: "sent back" is no receipt.
        told = _close(client, sol, work["id"], key="close-1")
        assert told.status_code == 409, told.text
        body = told.json()
        assert body["code"] == "approval_sent_back"
        assert note in body["detail"] and "make this call again" in body["detail"]
        assert body["approval"]["id"] == first["id"]
        assert _ok(client.get(f"/issues/{work['id']}", headers=ADMIN))["status"] == (
            "open"
        )

        # The attempt after it asks afresh: a new pending request, even under
        # the same idempotency key.
        again = _close(client, sol, work["id"], key="close-1")
        assert again.status_code == 202, again.text
        second = again.json()["approval"]
        assert second["id"] != first["id"] and second["state"] == "pending"
        assert second["ask_again"] is False

        # Approved, the same call closes the issue.
        _ok(_decide(client, second["id"], "approve"))
        closed = _close(client, sol, work["id"], key="close-1")
        assert closed.status_code == 200, closed.text
        assert closed.json()["status"] == "done"

        # The trail says what happened, in order, and whose act each was.
        conn = db.connect(db_file)
        try:
            trail = [
                (row["verb"], row["actor_id"])
                for row in conn.execute(
                    "SELECT verb, actor_id FROM activity WHERE target_kind = 'issue' "
                    "AND target_id = ? AND verb LIKE 'approval_%' ORDER BY id",
                    (work["id"],),
                )
            ]
            read_at = conn.execute(
                "SELECT consumed_at FROM approval_requests WHERE id = ?",
                (first["id"],),
            ).fetchone()["consumed_at"]
        finally:
            conn.close()
        sol_id = sol["user"]["id"]
        assert trail == [
            ("approval_requested", sol_id),
            ("approval_sent_back", 1),
            ("approval_consumed", sol_id),  # the note was read
            ("approval_requested", sol_id),
            ("approval_approved", 1),
            ("approval_consumed", sol_id),  # the approval was spent
        ]
        assert read_at is not None


def test_a_note_sent_back_is_on_the_requesters_desk_until_it_is_read(tmp_path):
    """The acceptance run's gap: a seat told "sent back" by an event made four
    reads looking for the note, because only the refused call carried it."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)
        other = onboard_agent(client, email="terra@e.com", name="Terra")
        first = _close(client, sol, work["id"]).json()["approval"]
        note = "Add a test for zero yen first."
        _ok(_decide(client, first["id"], "send_back", note))

        desk = _desk(client, sol)
        waiting = desk["work"]["waiting_on_operator"]
        assert waiting["total"] == 1
        (item,) = waiting["items"]
        assert item["kind"] == "approval" and item["id"] == first["id"]
        assert item["sent_back"] is True and item["decision_note"] == note
        assert item["decided_by"] == {"id": 1, "name": "Ann"}
        # The note is the operator's words, and says so.
        assert item["authored_by"] == {"id": 1, "is_agent": False}
        assert "`sent_back`" in waiting["meaning"]
        # The desk's next move says what to do; it names no tool, because the
        # call to make again is the one that was refused.
        (move,) = [m for m in desk["next"] if "sent back" in m["why"]]
        assert move["tool"] is None and "issue.close" in move["why"]
        assert f"issue #{work['id']}" in move["why"]
        assert note not in move["why"]  # a why never carries a person's words

        # The event a requester waits on says where the note is.
        conn = db.connect(db_file)
        try:
            detail = conn.execute(
                "SELECT detail FROM activity WHERE verb = 'approval_sent_back'"
            ).fetchone()["detail"]
        finally:
            conn.close()
        assert "next attempt" in detail and "desk" in detail

        # Nobody else's desk carries it.
        assert _desk(client, other)["work"]["waiting_on_operator"]["total"] == 0

        # Reading the desk is not delivery: the next attempt still answers once.
        told = _close(client, sol, work["id"])
        assert told.status_code == 409 and told.json()["code"] == "approval_sent_back"
        # Delivered, it leaves the desk.
        after = _desk(client, sol)
        assert after["work"]["waiting_on_operator"]["total"] == 0
        assert not [m for m in after["next"] if "sent back" in m["why"]]

        # A plain decision's event keeps its short detail.
        second = _close(client, sol, work["id"]).json()["approval"]
        _ok(_decide(client, second["id"], "approve"))
        conn = db.connect(db_file)
        try:
            approved = conn.execute(
                "SELECT detail FROM activity WHERE verb = 'approval_approved'"
            ).fetchone()["detail"]
        finally:
            conn.close()
        assert approved == f"issue.close (approval #{second['id']})"


def test_a_plain_rejection_stays_permanent(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)
        first = _close(client, sol, work["id"]).json()["approval"]
        rejected = _ok(_decide(client, first["id"], "reject", "not this one"))
        assert rejected["ask_again"] is False
        for _attempt in range(3):
            refused = _close(client, sol, work["id"])
            assert refused.status_code == 409
            assert refused.json()["code"] == "approval_rejected"
            assert refused.json()["approval"]["id"] == first["id"]
        # No new request was made, and the answer was never "spent".
        pending = _ok(client.get("/approvals?state=pending", headers=ADMIN))
        assert pending == []
        assert (
            _ok(client.get(f"/approvals/{first['id']}", headers=ADMIN))["consumed_at"]
            is None
        )


def test_send_back_needs_a_note_and_a_later_rejection_is_still_final(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)
        first = _close(client, sol, work["id"]).json()["approval"]

        # "Not yet" with nothing to do first is refused, and decides nothing.
        for note in (None, "", "   "):
            empty = _decide(client, first["id"], "send_back", note)
            assert empty.status_code == 422, empty.text
        assert _ok(client.get(f"/approvals/{first['id']}", headers=ADMIN))["state"] == (
            "pending"
        )

        _ok(_decide(client, first["id"], "send_back", "Run the tests first."))
        assert _close(client, sol, work["id"]).json()["code"] == "approval_sent_back"
        second = _close(client, sol, work["id"]).json()["approval"]
        _ok(_decide(client, second["id"], "reject", "no after all"))
        # The newest answer governs: an earlier "not yet" does not reopen it.
        for _attempt in range(2):
            assert _close(client, sol, work["id"]).json()["code"] == "approval_rejected"


def test_a_sent_back_close_on_completion_names_the_retry(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)

        def complete_and_close():
            lease = _claim(client, sol, work["id"])
            return _ok(
                client.post(
                    f"/issues/{work['id']}/complete",
                    json={"generation": lease["generation"], "close_status": "done"},
                    headers=bearer(sol),
                )
            )

        first = complete_and_close()["close"]
        assert first["applied"] is False and first["code"] == "approval_required"
        _ok(_decide(client, first["approval"]["id"], "send_back", "Add a test."))

        told = complete_and_close()["close"]
        assert told["applied"] is False and told["code"] == "approval_sent_back"
        assert told["approval"]["decision_note"] == "Add a test."
        assert told["next"]["tool"] == "update_issue"
        assert told["next"]["arguments"] == {"issue_id": work["id"], "status": "done"}

        # Read once: the completion after it asks again.
        again = complete_and_close()["close"]
        assert again["code"] == "approval_required"
        assert again["approval"]["id"] != first["approval"]["id"]


def test_the_operators_page_has_the_third_decision(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)
        first = _close(client, sol, work["id"]).json()["approval"]
        login(client, "a@e.com")

        page = " ".join(client.get("/admin/agents").text.split())
        assert 'name="decision" value="send_back"' in page
        assert "To say &#34;not yet&#34;" in page or 'To say "not yet"' in page

        decided = client.post(
            f"/admin/approvals/{first['id']}/decision",
            data={"decision": "send_back", "note": "Update the README first."},
            follow_redirects=False,
        )
        assert decided.status_code == 303
        assert decided.headers["location"] == "/admin/agents?decided=send_back"
        landed = client.get(decided.headers["location"]).text
        assert "Sent back: the requester reads your note" in landed
        told = _close(client, sol, work["id"]).json()
        assert told["code"] == "approval_sent_back"
        assert "Update the README first." in told["detail"]


def test_a_control_sent_during_a_parked_wait_rides_on_that_answer(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        run = bearer(sol, run="sol-run-1")
        bound = _ok(
            client.post("/issues", json={"title": "bind the run"}, headers=run), 201
        )
        newest = _ok(client.get("/events?limit=200", headers=run))["next_after"]
        assert bound["id"]

        # Authentication looked before the wait began; the control arrives while
        # the request is parked, on an issue the waiter is not waiting on.
        sender = threading.Timer(0.3, _steer, args=(TestClient(app), "sol-run-1"))
        sender.start()
        try:
            waited = client.get(
                f"/events?after={newest}&wait=2&kind=issue&target={bound['id']}",
                headers=run,
            )
        finally:
            sender.join()
        assert waited.status_code == 200, waited.text
        # It said "timeout" here until the recovery acceptance run, where a seat
        # looping on waits read that word five times beside a steer and never
        # opened it (R2.4): the control ends the wait and is its outcome.
        assert waited.json()["wait"]["outcome"] == "asked"
        assert waited.json()["wait"]["elapsed_seconds"] < 1.9
        assert waited.json()["events"] == []
        assert waited.headers[ASKED].startswith("run_control=")


def test_only_a_plain_value_becomes_the_header():
    assert middleware._declared_asked(
        {"state": {"asked": "run_control=1; kind=steer; total=1"}}
    ) == (b"run_control=1; kind=steer; total=1")
    for state in (
        None,
        {},
        {"asked": None},
        {"asked": 7},
        {"asked": "a\r\nb"},
        {"asked": "é"},
    ):
        assert middleware._declared_asked({"state": state}) is None


def test_a_note_that_could_not_be_recorded_as_read_is_delivered_again(
    tmp_path, monkeypatch
):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol, work = _gated_close(client)
        first = _close(client, sol, work["id"]).json()["approval"]
        _ok(_decide(client, first["id"], "send_back", "Run the tests first."))

        def broken(conn, request):
            raise RuntimeError("database is locked")

        with monkeypatch.context() as patched:
            patched.setattr(approval_commands, "deliver_sent_back", broken)
            told = _close(client, sol, work["id"])
        # The answer still goes out, and nothing was recorded as read.
        assert told.status_code == 409 and told.json()["code"] == "approval_sent_back"
        # So the next attempt delivers the note again instead of asking over a
        # note the agent may never have seen.
        again = _close(client, sol, work["id"])
        assert again.status_code == 409 and again.json()["code"] == "approval_sent_back"
        assert _close(client, sol, work["id"]).status_code == 202
