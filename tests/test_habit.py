"""A tool takes what the agent is already holding (docs/plans/archive/HABIT_SPEC.md).

WHY: ten sessions of agents that had never seen Athena built a small program,
and every call was logged (docs/plans/reports/habit-study-2026-11-29.md). The
work got done. What the log shows is a cost paid a little on every call: an
agent holds `TALLY-6` and thirty-three tools want a number; a one-line question
needs four texts and a token the agent must fetch first; the tag it is told to
pass has the same name as one it must not. Each is held here by the call an
agent actually makes, over the protocol, and the answer it gets.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from support import (
    ADMIN,
    bearer,
    bootstrap,
    make_app,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

from athena.aegis import answer_glossary, lease_commands, run_state
from athena.core import db
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient


def _workspace(client, *, private: bool = False) -> dict:
    """A project TALLY with one issue assigned to a new seat, Sol."""
    bootstrap(client)
    project = client.post(
        "/projects", json={"name": "Tally", "key": "TALLY"}, headers=ADMIN
    )
    assert project.status_code == 201, project.text
    sol = onboard_agent(client)
    issue = client.post(
        "/issues",
        json={
            "title": "Storage layer",
            "project_id": project.json()["id"],
            "assignee_id": sol["user"]["id"],
        },
        headers=ADMIN,
    )
    assert issue.status_code == 201, issue.text
    if private:
        hidden = client.put(
            f"/projects/{project.json()['id']}/visibility",
            json={"visibility": "private"},
            headers=ADMIN,
        )
        assert hidden.status_code == 200, hidden.text
    return {"sol": sol, "issue": issue.json(), "project": project.json()}


def _server(app, onboarded, *, profile: str | None = None):
    """The server an onboarded agent's printed config builds, and its client."""
    env = dict(onboarded["mcp_config"]["mcpServers"]["athena"]["env"])
    if profile is not None:
        env[mcp_server.PROFILE_ENV] = profile
    api = AthenaClient(
        client=TestClient(app, headers=bearer(env["ATHENA_TOKEN"])),
        run_id=f"{onboarded['user']['name'].lower()}-run",
    )
    server = mcp_server.build_server(
        api,
        scopes=mcp_server.probe_scopes(api),
        profile=mcp_server.profile_from_env(env),
    )
    return server, api


def _call(server, *calls):
    """Each call's (answer, refused) over the protocol, in one session."""

    async def play():
        async with mcp_sessions(server) as (session,):
            out = []
            for name, arguments in calls:
                result = await session.call_tool(name, arguments)
                (block,) = result.content
                out.append((json.loads(block.text), bool(result.isError)))
            return out

    return run_agents(play())


def _ok(server, name, **arguments) -> dict:
    ((answer, refused),) = _call(server, (name, arguments))
    assert not refused, answer
    return answer


def _refused(server, name, **arguments) -> dict:
    ((answer, refused),) = _call(server, (name, arguments))
    assert refused, answer
    return answer


# ── E1: one way to name an issue ────────────────────────────────────────────


def test_a_key_names_an_issue_on_every_tool_that_takes_one(tmp_path):
    """WHY: 33 tools took only the number. A desk row, a work context and the
    operator's own words all show the key."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        number, key = made["issue"]["id"], made["issue"]["key"]
        assert key == "TALLY-1"
        server, _ = _server(app, made["sol"])

        said = _ok(server, "comment_on_issue", issue_id=key, body="Reading it.")
        assert said["issue_id"] == number
        assert (
            _ok(server, "update_issue", issue_id=key, priority="high")["id"] == number
        )
        assert _ok(server, "get_issue_lease", issue_id=key) == {"found": False}
        listed = _ok(server, "list_issue_comments", issue_id=key)
        assert [row["id"] for row in listed["items"]] == [said["id"]]
        assert _ok(server, "get_issue", issue_id=key)["id"] == number
        packet = _ok(server, "get_issue_work_context", issue_id=key)
        assert packet["issue"]["id"] == number


def test_the_names_agents_reach_for_are_taken_as_issue_id(tmp_path):
    """WHY: twelve calls in the study were refused for the name alone: `issue`
    seven times, `key` three, `ref` twice on a tool that has no such
    argument, because two tools do."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        number, key = made["issue"]["id"], made["issue"]["key"]
        server, _ = _server(app, made["sol"])

        assert _ok(server, "list_issue_comments", ref=key)["count"] == 0
        assert (
            _ok(server, "comment_on_issue", issue=number, body="x")["issue_id"]
            == number
        )
        assert _ok(server, "get_issue_lease", key=key) == {"found": False}
        assert _ok(server, "get_issue", key=key)["id"] == number
        assert _ok(server, "get_issue_work_context", issue=key)["issue"]["id"] == number
        # `ref` is what the two reads listed until now: it still answers.
        assert _ok(server, "get_issue", ref=key)["id"] == number
        assert (
            _ok(server, "get_issue_work_context", ref=str(number))["issue"]["id"]
            == number
        )
        # A number that arrives as text is that number.
        assert _ok(server, "get_issue_lease", issue_id=str(number)) == {"found": False}


def test_what_names_no_issue_is_refused_in_those_words(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])

        for wrong in ("TALLY 1", "the storage one", "TALLY-0", "-1"):
            answer = _refused(server, "get_issue_lease", issue_id=wrong)
            assert answer["code"] == "invalid_arguments", wrong
            assert mcp_server.NOT_AN_ISSUE in answer["detail"], wrong
        # Two names for one call are not merged: the second is an argument the
        # tool does not take, and is refused as any other.
        both = _refused(server, "get_issue_lease", issue_id=1, issue="TALLY-1")
        assert both["code"] == "invalid_arguments" and "issue" in both["detail"]
        assert "ref" not in both["valid_arguments"]


def test_an_issue_the_caller_may_not_see_reads_as_missing_by_key_too(tmp_path):
    """Visibility is frozen: hidden reads as missing, never 403. A key is read
    as the caller, so it answers for a hidden issue what it answers for none."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client, private=True)
        server, _ = _server(app, made["sol"])

        hidden = _refused(server, "comment_on_issue", issue_id="TALLY-1", body="x")
        absent = _refused(server, "comment_on_issue", issue_id="TALLY-99", body="x")
        assert hidden["status_code"] == absent["status_code"] == 404
        assert hidden["code"] == absent["code"]
        assert hidden["detail"] == absent["detail"]


def test_a_key_is_read_once_a_session(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, api = _server(app, made["sol"])
        reads: list[str] = []
        read = api.get_issue
        monkeypatch.setattr(
            api, "get_issue", lambda ref: reads.append(ref) or read(ref)
        )

        _call(
            server,
            ("get_issue_lease", {"issue_id": "TALLY-1"}),
            ("list_issue_comments", {"issue_id": "TALLY-1"}),
            ("get_issue_lease", {"key": "TALLY-1"}),
        )
        assert reads == ["TALLY-1"]


def test_every_listing_shows_issue_id_as_a_number_or_a_key_and_no_ref(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        for profile in ("seat", "seat+knowledge", "conductor", "full"):
            server, _ = _server(app, made["sol"], profile=profile)

            async def listing(server=server):
                async with mcp_sessions(server) as (session,):
                    return (await session.list_tools()).tools

            takes_an_issue = 0
            for tool in run_agents(listing()):
                properties = tool.inputSchema.get("properties", {})
                assert "ref" not in properties, (profile, tool.name)
                if "issue_id" in properties:
                    takes_an_issue += 1
                    kinds = properties["issue_id"]["type"]
                    assert {"integer", "string"} <= set(kinds), (profile, tool.name)
            assert takes_an_issue >= 12, profile
    assert "issue_id is an issue's number or its key" in mcp_server.SERVER_INSTRUCTIONS


def test_an_unknown_tool_name_is_answered_with_what_was_meant(tmp_path):
    """WHY: `list_comments` was tried four times and `get_page` by a seat
    whose set has no page tool. Each was answered "Unknown tool", and the
    agent went back to the list to search it by hand."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"], profile="seat")

        # `list_comments` and `add_comment` answer as the tools they mean (E12).
        comments = _refused(server, "get_comments", issue_id=1)
        assert comments["code"] == "unknown_tool"
        assert "list_issue_comments" in comments["closest"]
        assert "list_issue_comments" in comments["detail"]
        assert (
            "comment_on_issue" in _refused(server, "post_comment", body="x")["closest"]
        )

        page = _refused(server, "get_page", page_id=1)
        assert page["code"] == "unknown_tool" and page["not_in_session"] is True
        assert "not in this session's tool set" in page["detail"]
        assert "closest" not in page

        nothing = _refused(server, "frobnicate")
        assert nothing["detail"] == "Unknown tool: frobnicate"
        assert "closest" not in nothing and "not_in_session" not in nothing


# ── E2: a question takes a question ─────────────────────────────────────────


def _claimed(server) -> dict:
    picked = _ok(server, "claim_next_ready")
    assert picked["claimed"] is True, picked
    return picked


def test_a_question_is_asked_with_its_text_and_nothing_else(tmp_path):
    """WHY: "For a one-line question it felt heavy." The yield was refused for
    missing evidence and resume instructions, the resume for a missing
    generation."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        number = made["issue"]["id"]
        server, _ = _server(app, made["sol"])
        _claimed(server)

        asked = _ok(
            server,
            "yield_claim",
            issue_id="TALLY-1",
            reason="needs_input",
            blocking_question="Where is the repository?",
        )
        assert asked["state"] == "awaiting_resume" and asked["reason"] == "needs_input"
        assert _ok(server, "get_issue_lease", issue_id=number) == {"found": False}
        conn = db.connect(db_file)
        try:
            (question,) = run_state.open_questions(conn, actor=None)["items"]
        finally:
            conn.close()
        assert question["blocking_question"] == "Where is the repository?"

        answered = client.post(
            f"/issues/{number}/comments",
            json={"body": "work/sol, branch master."},
            headers=ADMIN,
        )
        assert answered.status_code == 201, answered.text

        tag = _ok(server, "get_issue", issue_id=number)["_etag"]
        reclaimed = _ok(server, "claim_issue", issue_id=number, if_match=tag)
        # Its own question: the claim resumed it (D91 of
        # docs/plans/archive/MEASURED_SPEC.md), so the resume, once refused for a
        # missing generation, is no call at all.
        assert reclaimed["resumed"] is True
        assert reclaimed["resumed_handoff"]["state"] == "resumed"
        done = _ok(server, "complete_claim", issue_id=number, close_status="done")
        assert done["released"] is True and done["close"]["applied"] is True


def test_handing_work_back_still_says_what_was_attempted(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])
        _claimed(server)

        bare = _refused(
            server,
            "yield_claim",
            issue_id=1,
            reason="blocked",
            blocking_question="The storage format is undecided.",
        )
        assert bare["code"] == "invalid_arguments"
        assert "attempted_work and resume_instructions" in bare["detail"]
        assert _ok(server, "get_issue_lease", issue_id=1)["active"] is True

        handed = _ok(
            server,
            "yield_claim",
            issue_id=1,
            reason="blocked",
            blocking_question="The storage format is undecided.",
            attempted_work="Read the product page; wrote nothing.",
            resume_instructions="Decide the format, then start with store.py.",
        )
        assert handed["state"] == "awaiting_resume"


def test_only_the_holder_finishes_without_naming_the_lease(tmp_path):
    """The generation is filled in from the issue's lease as it stands. Whose
    lease it is stays the server's to check: another agent that leaves it out
    is refused, and the holder's lease is untouched."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        number = made["issue"]["id"]
        server, _ = _server(app, made["sol"])
        terra = onboard_agent(client, email="terra@e.com", name="Terra")
        other, _ = _server(app, terra)

        unheld = _refused(server, "complete_claim", issue_id=number)
        assert unheld["code"] in {"lease_generation_required", "claim_required"}

        _claimed(server)
        barred = _refused(other, "complete_claim", issue_id=number)
        assert barred["status_code"] in {403, 409}
        assert _ok(server, "get_issue_lease", issue_id=number)["active"] is True
        assert _ok(server, "complete_claim", issue_id=number)["released"] is True


def test_resuming_with_nothing_open_says_so(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])
        _claimed(server)
        nothing = _refused(server, "resume_claim_handoff", issue_id=1)
        assert nothing["code"] == "invalid_arguments"
        assert "no open handoff" in nothing["detail"]


# ── E3: one name for an ETag ────────────────────────────────────────────────


def test_beside_an_issue_the_only_etag_is_the_issues(tmp_path):
    """WHY: "the same name `_etag` appears in get_issue and as the packet's own
    top-level key in the work context ... I took the last `_etag` in the
    output." It was refused 412."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])

        issue_tag = _ok(server, "get_issue", issue_id=1)["_etag"]
        for options in ({}, {"brief": True}):
            packet = _ok(server, "get_issue_work_context", issue_id=1, **options)
            assert "_etag" not in packet and "work_context_etag" not in packet
            assert packet["issue_etag"] == issue_tag, options
        # The packet's own tag is in the explained packet, under its own name.
        explained = _ok(server, "get_issue_work_context", issue_id=1, explain=True)
        assert "_etag" not in explained and explained["issue_etag"] == issue_tag
        assert explained["work_context_etag"] not in (None, issue_tag)
        claimed = _ok(server, "claim_issue", issue_id=1, if_match=packet["issue_etag"])
        assert claimed["active"] is True
    assert "two names" not in mcp_server.SERVER_INSTRUCTIONS


# ── E4 and E5: waiting, and the desk ────────────────────────────────────────


def _team(client) -> dict:
    """Ann the operator, Cora the conductor, Sol the seat, and project TALLY."""
    bootstrap(client)
    project = client.post(
        "/projects", json={"name": "Tally", "key": "TALLY"}, headers=ADMIN
    )
    assert project.status_code == 201, project.text
    cora = onboard_agent(client, email="cora@e.com", name="Cora")
    return {"project": project.json(), "cora": cora, "sol": onboard_agent(client)}


def _issue(client, headers, **fields) -> dict:
    made = client.post("/issues", json=fields, headers=dict(headers))
    assert made.status_code == 201, made.text
    return made.json()


def _lanes(desk: dict, group: str = "work") -> set[str]:
    return set(desk[group])


def test_a_wait_goes_on_from_where_the_session_is(tmp_path):
    """WHY: three of four agents that waited sent their first cursor again and
    again. 41 of 68 waits answered at once with events the agent had already
    been given, so a wait was a poll."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])

        first = _ok(server, "wait_for_events", wait=0)
        assert first["events"] and "continued_from" not in first
        place = first["next_after"]
        assert place == first["events"][-1]["id"]

        # The same cursor again, waiting: nothing is repeated, and the answer
        # says where it went on from.
        again = _ok(server, "wait_for_events", after=0, wait=1)
        assert again["events"] == [] and again["wait"]["outcome"] == "timeout"
        assert again["continued_from"] == place and again["next_after"] == place

        # No cursor at all goes on too, and is given only what is new.
        said = client.post(
            "/issues/1/comments", json={"body": "Use SQLite."}, headers=ADMIN
        )
        assert said.status_code == 201, said.text
        news = _ok(server, "wait_for_events", wait=1)
        assert [event["verb"] for event in news["events"]] == ["commented"]
        assert news["continued_from"] == place and news["next_after"] > place

        # Asked for again on purpose (wait=0 with a cursor) it is all there, and
        # the answer counts what the session already had.
        reread = _ok(server, "wait_for_events", after=0, wait=0)
        assert len(reread["events"]) == len(first["events"]) + 1
        assert reread["repeated"] == len(reread["events"])
        assert "continued_from" not in reread


def test_each_read_keeps_its_own_place(tmp_path):
    """A filtered read can omit events, so it moves no other read's place: the
    unfiltered read still starts where it was."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])

        mine = _ok(server, "wait_for_events", wait=0, kind="issue", target=1)
        assert mine["events"] and "continued_from" not in mine
        everything = _ok(server, "wait_for_events", wait=0)
        assert "continued_from" not in everything
        assert len(everything["events"]) > len(mine["events"])
        # A cursor ahead of the session's place is where to start elsewhere.
        ahead = _ok(server, "wait_for_events", after=mine["next_after"], wait=0)
        assert "continued_from" not in ahead and "repeated" not in ahead
        # A second session starts from the first event, not from this one's place.
        other, _ = _server(app, made["sol"])
        assert _ok(other, "wait_for_events", wait=0)["events"] == everything["events"]


def test_an_issue_that_waits_on_another_is_on_the_desk_with_the_wait(tmp_path):
    """WHY: an assigned issue with an open blocker was on no lane. Its seat
    read "nothing is asked of you and nothing is ready", polled the whole feed
    and read verbs to learn when the issue before its own had closed."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        project = team["project"]["id"]
        sol = team["sol"]
        storage = _issue(client, ADMIN, title="Storage", project_id=project)
        cli = _issue(
            client,
            ADMIN,
            title="CLI",
            project_id=project,
            assignee_id=sol["user"]["id"],
        )
        linked = client.post(
            f"/issues/{cli['id']}/links",
            json={"relation": "blocked_by", "target_ref": str(storage["id"])},
            headers=ADMIN,
        )
        assert linked.status_code == 201, linked.text
        server, _ = _server(app, sol)

        desk = _ok(server, "my_desk")
        (row,) = desk["work"]["blocked"]["items"]
        assert row["issue"]["key"] == "TALLY-2" and row["hidden_blockers"] == 0
        assert [b["key"] for b in row["blocked_by"]] == ["TALLY-1"]
        assert "ready" not in desk["work"]
        (move,) = desk["next"]
        assert move["tool"] == "wait_for_events"
        assert move["arguments"] == {
            "kind": "issue",
            "target": storage["id"],
            "after": desk["signals"]["latest_visible_event_id"],
        }
        assert (
            f"issue #{cli['id']} of yours waits on issue #{storage['id']}"
            in (move["why"])
        )
        # The move, as given, answers with what happens next on the blocker, not
        # its past, and with nothing that happens elsewhere.
        assert _ok(server, move["tool"], wait=0, **move["arguments"])["events"] == []
        for issue_id in (cli["id"], storage["id"]):
            said = client.post(
                f"/issues/{issue_id}/comments", json={"body": "news"}, headers=ADMIN
            )
            assert said.status_code == 201, said.text
        waited = _ok(server, move["tool"], wait=0, **move["arguments"])
        assert {event["target_id"] for event in waited["events"]} == {storage["id"]}

        # Once the blocker is done the issue is ready, and the lane is gone.
        tag = client.get(f"/issues/{storage['id']}", headers=ADMIN).headers["ETag"]
        closed = client.patch(
            f"/issues/{storage['id']}",
            json={"status": "done"},
            headers={**ADMIN, "If-Match": tag},
        )
        assert closed.status_code == 200, closed.text
        desk = _ok(server, "my_desk")
        assert "blocked" not in desk["work"]
        assert [r["issue"]["key"] for r in desk["work"]["ready"]["items"]] == [
            "TALLY-2"
        ]


def test_a_blocker_the_seat_cannot_see_is_counted_and_not_named(tmp_path):
    """Hidden reads as missing: the lane says something blocks, never what."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        sol = team["sol"]
        secret = client.post(
            "/projects", json={"name": "Secret", "key": "SEC"}, headers=ADMIN
        ).json()
        hidden = _issue(client, ADMIN, title="Rotate keys", project_id=secret["id"])
        mine = _issue(
            client,
            ADMIN,
            title="CLI",
            project_id=team["project"]["id"],
            assignee_id=sol["user"]["id"],
        )
        linked = client.post(
            f"/issues/{mine['id']}/links",
            json={"relation": "blocked_by", "target_ref": str(hidden["id"])},
            headers=ADMIN,
        )
        assert linked.status_code == 201, linked.text
        private = client.put(
            f"/projects/{secret['id']}/visibility",
            json={"visibility": "private"},
            headers=ADMIN,
        )
        assert private.status_code == 200, private.text
        server, _ = _server(app, sol)

        desk = _ok(server, "my_desk")
        (row,) = desk["work"]["blocked"]["items"]
        assert row["blocked_by"] == [] and row["hidden_blockers"] == 1
        assert "Rotate" not in json.dumps(desk) and "SEC-" not in json.dumps(desk)
        (move,) = desk["next"]
        assert move["arguments"] == {
            "after": desk["signals"]["latest_visible_event_id"]
        }


def test_work_left_open_is_on_the_desk_of_whoever_answers_for_it(tmp_path):
    """WHY: three slices were finished and left open for the conductor, whose
    desk said nothing was asked of it. It found them because it distrusted the
    desk. And no completion of ten said who would look at the work next."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        cora, sol = team["cora"], team["sol"]
        project = team["project"]["id"]
        outcome = _issue(client, bearer(cora), title="Tally v1", project_id=project)
        piece = _issue(
            client,
            bearer(cora),
            title="Storage layer",
            project_id=project,
            parent_id=outcome["id"],
            assignee_id=sol["user"]["id"],
        )
        seat, _ = _server(app, sol)
        conductor, _ = _server(app, cora)
        assert "to_check" not in _ok(conductor, "my_desk")["work"]

        assert _ok(seat, "claim_next_ready")["issue"]["id"] == piece["id"]
        done = _ok(seat, "complete_claim", issue_id=piece["key"])
        assert done["issue_still_open"] is True
        assert done["to_check_by"] == [{"id": cora["user"]["id"], "name": "Cora"}]
        assert lease_commands.LEFT_FOR_CHECK in done["next"]["hint"]

        desk = _ok(conductor, "my_desk")
        (row,) = desk["work"]["to_check"]["items"]
        assert row["issue"]["key"] == piece["key"]
        assert row["completed_by"] == {"id": sol["user"]["id"], "name": "Sol"}
        assert row["completed_at"].endswith("Z")
        # The row carries what the issue asked and what was said of it (M6,
        # tests/test_to_check_detail.py), so the move is the check itself.
        move = desk["next"][0]
        assert (move["tool"], move["arguments"]) == (
            "comment_on_issue",
            {"issue_id": piece["id"]},
        )
        assert "left it open for you" in move["why"]
        # Whoever finished it is not asked to check it.
        assert "to_check" not in _ok(seat, "my_desk")["work"]

        # Saying what is missing takes it off, and offers it back marked.
        _ok(conductor, "comment_on_issue", issue_id=piece["key"], body="No tests.")
        assert "to_check" not in _ok(conductor, "my_desk")["work"]
        (again,) = _ok(seat, "my_desk")["work"]["ready"]["items"]
        back = again["back_to_you"]
        assert back["by"] == {"id": cora["user"]["id"], "name": "Cora"}
        assert back["how"] == "commented" and back["at"].endswith("Z")

        # Finished again and closed by its completer: closing your own work
        # is not checking it (D85). It stays on the checker's desk, marked
        # closed, and the completion says so.
        _ok(seat, "claim_next_ready")
        closed = _ok(seat, "complete_claim", issue_id=piece["key"], close_status="done")
        assert closed["issue_still_open"] is False
        assert closed["to_check_by"] == [{"id": cora["user"]["id"], "name": "Cora"}]
        assert lease_commands.CLOSED_FOR_CHECK in closed["next"]["hint"]
        desk = _ok(conductor, "my_desk")
        (row,) = desk["work"]["to_check"]["items"]
        assert row["issue"]["key"] == piece["key"] and row["closed"] is True
        move = desk["next"][0]
        assert "completed and closed" in move["why"]
        assert "comment that it is checked or reopen it" in move["why"]
        # The seat is not offered it: a closed issue is not ready work.
        assert "ready" not in _ok(seat, "my_desk")["work"]
        # Saying it is checked takes it off.
        _ok(conductor, "comment_on_issue", issue_id=piece["key"], body="Checked.")
        assert "to_check" not in _ok(conductor, "my_desk")["work"]


def test_a_new_ready_issue_is_not_marked_as_back(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])
        (row,) = _ok(server, "my_desk")["work"]["ready"]["items"]
        assert "back_to_you" not in row
        full = _ok(server, "my_desk", explain=True)["work"]["ready"]["items"][0]
        assert full["back_to_you"] is None


def test_the_delegator_and_the_creator_both_answer_for_it(tmp_path):
    """The operator files an issue, the conductor hands it to a seat: either
    may check what comes back, and the completion names both."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        cora, sol = team["cora"], team["sol"]
        bug = _issue(
            client,
            ADMIN,
            title="Bug",
            project_id=team["project"]["id"],
            assignee_id=cora["user"]["id"],
        )
        handed = client.post(
            f"/issues/{bug['id']}/contributors",
            json={"user_id": sol["user"]["id"]},
            headers=bearer(cora),
        )
        assert handed.status_code == 201, handed.text
        seat, _ = _server(app, sol)
        conductor, _ = _server(app, cora)

        _ok(seat, "claim_next_ready")
        done = _ok(seat, "complete_claim", issue_id=bug["id"])
        assert [who["name"] for who in done["to_check_by"]] == ["Cora", "Ann"]
        (row,) = _ok(conductor, "my_desk")["work"]["to_check"]["items"]
        assert row["issue"]["id"] == bug["id"]
        operator = client.get("/desk", headers=ADMIN).json()
        assert [r["issue"]["id"] for r in operator["work"]["to_check"]["items"]] == [
            bug["id"]
        ]
        # The operator closes it: it leaves both desks.
        tag = client.get(f"/issues/{bug['id']}", headers=ADMIN).headers["ETag"]
        closed = client.patch(
            f"/issues/{bug['id']}",
            json={"status": "done"},
            headers={**ADMIN, "If-Match": tag},
        )
        assert closed.status_code == 200, closed.text
        assert "to_check" not in _ok(conductor, "my_desk")["work"]
        assert (
            client.get("/desk", headers=ADMIN).json()["work"]["to_check"]["items"] == []
        )


def test_a_completion_nobody_else_answers_for_says_so(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        sol = team["sol"]
        own = _issue(
            client, bearer(sol), title="Tidy up", assignee_id=sol["user"]["id"]
        )
        seat, _ = _server(app, sol)
        _ok(seat, "claim_next_ready")
        done = _ok(seat, "complete_claim", issue_id=own["id"])
        assert done["to_check_by"] == []
        assert lease_commands.LEFT_FOR_NOBODY in done["next"]["hint"]


def test_an_account_that_cannot_see_the_issue_is_not_asked_to_check_it(tmp_path):
    """Visibility is frozen: a creator shut out of a project that went private
    is not named by the completion, and its desk says nothing of the issue."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        cora, sol = team["cora"], team["sol"]
        project = team["project"]["id"]
        piece = _issue(
            client,
            bearer(cora),
            title="Storage layer",
            project_id=project,
            assignee_id=sol["user"]["id"],
        )
        private = client.put(
            f"/projects/{project}/visibility",
            json={"visibility": "private"},
            headers=ADMIN,
        )
        assert private.status_code == 200, private.text
        member = client.post(
            f"/projects/{project}/members",
            json={"user_id": sol["user"]["id"]},
            headers=ADMIN,
        )
        assert member.status_code == 201, member.text
        seat, _ = _server(app, sol)
        conductor, _ = _server(app, cora)

        _ok(seat, "claim_next_ready")
        done = _ok(seat, "complete_claim", issue_id=piece["id"])
        assert done["to_check_by"] == []
        desk = _ok(conductor, "my_desk")
        assert "to_check" not in desk["work"]
        assert "Storage layer" not in json.dumps(desk)


def test_a_lean_desk_leaves_out_a_lane_with_nothing_in_it(tmp_path):
    """WHY: an idle desk spent most of its bytes on lanes that each said
    "none", on every read. A lane absent from a lean desk is empty; the
    explained desk carries every lane, empty or not."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        server, _ = _server(app, team["sol"])

        idle = _ok(server, "my_desk")
        assert idle["asks"] == {} and idle["work"] == {}
        assert [move["tool"] for move in idle["next"]] == ["wait_for_events"]
        size = len(json.dumps(idle, separators=(",", ":")).encode())
        assert size < 900, size

        full = _ok(server, "my_desk", explain=True)
        assert _lanes(full, "asks") == {
            "review_requests",
            "run_controls",
            "worker_kill_requests",
            "claim_handoffs",
            "questions",
        }
        assert _lanes(full) >= {
            "delegations",
            "ready",
            "waiting_on_operator",
            "to_check",
            "sub_issues_done",
            "blocked",
            "waiting_on",
            "leases",
        }
        assert all(
            answer_glossary.empty_lane(full["asks"][name]) for name in full["asks"]
        )

        # A lane with a row stays, whole; the empty ones beside it go.
        _issue(
            client,
            ADMIN,
            title="Storage layer",
            project_id=team["project"]["id"],
            assignee_id=team["sol"]["user"]["id"],
        )
        busy = _ok(server, "my_desk")
        assert _lanes(busy) == {"ready"}
        assert busy["work"]["ready"]["total"] == 1


# ── E6, E7 and E8: handing over, finishing, and the project's rules ─────────


def test_either_verb_alone_puts_the_issue_with_someone_who_answers_for_it(tmp_path):
    """WHY: "I wasn't sure assigning alone would put an issue on a builder's
    desk, so I did both." Delegating alone does: the issue is on the seat's
    desk, and what the seat finishes comes back to the delegator to check. It
    does not make the delegate the assignee, so a declined or removed
    delegation leaves nothing behind to re-route (D60, revised)."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        cora, sol = team["cora"], team["sol"]
        loose = _issue(
            client, bearer(cora), title="Bug", project_id=team["project"]["id"]
        )
        conductor, _ = _server(app, cora, profile="conductor")
        seat, _ = _server(app, sol)

        _ok(
            conductor,
            "delegate_issue",
            issue_id=loose["key"],
            agent_user_id=sol["user"]["id"],
        )
        assert _ok(conductor, "get_issue", issue_id=loose["id"])["assignee_id"] is None
        (row,) = _ok(seat, "my_desk")["work"]["ready"]["items"]
        assert row["issue"]["id"] == loose["id"]
        assert row["why"]["delegated_to_you"] is True

        _ok(seat, "claim_next_ready")
        done = _ok(seat, "complete_claim", issue_id=loose["id"])
        assert done["to_check_by"] == [{"id": cora["user"]["id"], "name": "Cora"}]
        (check,) = _ok(conductor, "my_desk")["work"]["to_check"]["items"]
        assert check["issue"]["id"] == loose["id"]

    listed = {
        tool.name: tool.description
        for tool in run_agents(
            mcp_server.build_server(object(), scopes=None).list_tools()
        )
    }
    delegating = " ".join(listed["delegate_issue"].split())
    assert "on that agent's desk, no assign needed" in delegating
    assert "delegate_issue" in listed["assign_issue"]


def _rules_workspace(client) -> dict:
    """TALLY, whose description links its conventions page twice over (by id
    and by title), a page in a private space, and an issue for Sol."""
    team = _team(client)
    space = client.post("/spaces", json={"key": "ENG", "name": "Eng"}, headers=ADMIN)
    assert space.status_code == 201, space.text
    conventions = client.post(
        f"/spaces/{space.json()['id']}/pages",
        json={"title": "How we work", "body": "Repository: /srv/git/tally.git"},
        headers=ADMIN,
    ).json()
    style = client.post(
        f"/spaces/{space.json()['id']}/pages",
        json={"title": "Style", "body": "Four spaces."},
        headers=ADMIN,
    ).json()
    secret = client.post(
        "/spaces", json={"key": "OPS", "name": "Ops"}, headers=ADMIN
    ).json()
    hidden = client.post(
        f"/spaces/{secret['id']}/pages",
        json={"title": "Keys", "body": "Rotate monthly."},
        headers=ADMIN,
    ).json()
    private = client.put(
        f"/spaces/{secret['id']}/visibility",
        json={"visibility": "private"},
        headers=ADMIN,
    )
    assert private.status_code == 200, private.text
    described = client.patch(
        f"/projects/{team['project']['id']}",
        json={
            "description": (
                f"Read [[page:{conventions['id']}]] before you start. "
                f"Style: [[Style]]. Keys: [[page:{hidden['id']}]]."
            )
        },
        headers=ADMIN,
    )
    assert described.status_code == 200, described.text
    issue = _issue(
        client,
        ADMIN,
        title="Bug in totals",
        project_id=team["project"]["id"],
        assignee_id=team["sol"]["user"]["id"],
    )
    return {**team, "issue": issue, "conventions": conventions, "style": style}


def test_a_projects_rules_travel_with_its_work(tmp_path):
    """WHY: the operator filed a bug and linked the outcome, not the
    conventions page. The builder on the seat set could not open a page,
    searched the disk for the repository, and asked."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _rules_workspace(client)
        seat, _ = _server(app, made["sol"])

        packet = _ok(seat, "get_issue_work_context", issue_id=made["issue"]["key"])
        rules = packet["project"]
        assert rules["key"] == "TALLY" and rules["name"] == "Tally"
        assert rules["description"]["text"].startswith("Read [[page:")
        assert rules["authored_by"] == {"id": 1, "is_agent": False}
        pages = rules["pages"]
        # In the order written; the private page is neither shown nor counted.
        assert [page["title"] for page in pages["items"]] == ["How we work", "Style"]
        assert pages["visible_total"] == 2 and pages["clipped"] is False
        first = pages["items"][0]
        assert first["body"]["text"] == "Repository: /srv/git/tally.git"
        assert first["authored_by"] == {"id": 1, "is_agent": False}
        assert "Rotate" not in json.dumps(packet)
        # The brief packet stays brief: the session was sent its project's
        # rules above, so here the project is one stub (D95).
        brief = _ok(
            seat, "get_issue_work_context", issue_id=made["issue"]["id"], brief=True
        )
        assert brief["project"]["unchanged"] is True
        assert "pages" not in brief["project"]


def test_a_page_the_issue_links_itself_is_not_repeated(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _rules_workspace(client)
        linked = _issue(
            client,
            ADMIN,
            title="Totals again",
            project_id=made["project"]["id"],
            assignee_id=made["sol"]["user"]["id"],
            body=f"See [[page:{made['conventions']['id']}]].",
        )
        seat, _ = _server(app, made["sol"])
        packet = _ok(seat, "get_issue_work_context", issue_id=linked["id"])
        outgoing = packet["references"]["outgoing"]["items"]
        assert [ref["id"] for ref in outgoing] == [made["conventions"]["id"]]
        assert [page["title"] for page in packet["project"]["pages"]["items"]] == [
            "Style"
        ]


def test_a_project_without_a_description_answers_as_before(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        server, _ = _server(app, made["sol"])
        assert "project" not in _ok(server, "get_issue_work_context", issue_id=1)
        full = client.get("/issues/1/work-context", headers=ADMIN).json()
        assert "project" not in full


def test_completing_says_its_two_endings_first():
    """WHY: five completions of ten said nothing, and four agents had to read
    twice that complete_claim does not close."""
    description = (
        mcp_server.build_server(object(), scopes=None)
        ._tool_manager.get_tool("complete_claim")
        .description
    )
    lead = description.strip().split("\n\n")[0]
    assert "close_status" in lead and "NOT closed" in lead and "to_check_by" in lead


# ── E9 to E12: what the acceptance run found ────────────────────────────────


def test_a_peers_check_leaves_the_work_on_the_checkers_desk(tmp_path):
    """WHY: in the acceptance run a peer re-checked two slices and passed them
    in a comment. A comment answered the completion, so both left the
    conductor's desk as though checked and went back to their builders, one of
    whom wrote "no work is left for me; closing is for Cora or Kevin"."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        cora, sol = team["cora"], team["sol"]
        terra = onboard_agent(client, email="terra@e.com", name="Terra")
        piece = _issue(
            client,
            bearer(cora),
            title="Reports",
            project_id=team["project"]["id"],
            assignee_id=sol["user"]["id"],
        )
        seat, _ = _server(app, sol)
        peer, _ = _server(app, terra)
        conductor, _ = _server(app, cora)
        _ok(seat, "claim_next_ready")
        _ok(seat, "complete_claim", issue_id=piece["key"])

        _ok(peer, "comment_on_issue", issue_id=piece["key"], body="PASS: 12 tests.")
        (row,) = _ok(conductor, "my_desk")["work"]["to_check"]["items"]
        assert row["issue"]["key"] == piece["key"]
        # Its builder is told, as before: a comment may say what is missing.
        (back,) = _ok(seat, "my_desk")["work"]["ready"]["items"]
        assert back["back_to_you"]["by"] == {"id": terra["user"]["id"], "name": "Terra"}

        # Whoever answers for it takes it off, by a comment or by closing it.
        _ok(conductor, "comment_on_issue", issue_id=piece["key"], body="Agreed.")
        assert "to_check" not in _ok(conductor, "my_desk")["work"]
        full = _ok(conductor, "my_desk", explain=True)["work"]["to_check"]
        assert "check comment leaves it here" in full["meaning"]


def test_the_projects_rules_come_right_after_the_issue(tmp_path):
    """WHY: the project block came last in the packet, at character 5,103 of
    6,746, after the hierarchy, comments and activity, and the seat it was
    for skipped it."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _rules_workspace(client)
        seat, _ = _server(app, made["sol"])
        lean = list(_ok(seat, "get_issue_work_context", issue_id=made["issue"]["id"]))
        full = list(
            client.get(
                f"/issues/{made['issue']['id']}/work-context", headers=ADMIN
            ).json()
        )
        for keys in (lean, full):
            assert keys[keys.index("issue") + 1 : keys.index("issue") + 3] == [
                "issue_etag",
                "project",
            ], keys


def test_whoever_can_link_issues_can_unlink_them(tmp_path):
    """WHY: link_issues was in the conductor's set and unlink_issues was not.
    A conductor blocked two checks on their slices and, to undo it, filed two
    new issues in their place."""
    for name, tools in mcp_server.PROFILES.items():
        if tools is not None and "link_issues" in tools:
            assert "unlink_issues" in tools, name
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        team = _team(client)
        cora = team["cora"]
        project = team["project"]["id"]
        slice_ = _issue(client, bearer(cora), title="Import", project_id=project)
        check = _issue(client, bearer(cora), title="Check import", project_id=project)
        conductor, _ = _server(app, cora, profile="conductor")
        _ok(
            conductor,
            "link_issues",
            issue_id=check["key"],
            target_ref=slice_["key"],
            relation="blocked_by",
        )
        unlinked = _ok(
            conductor,
            "unlink_issues",
            issue_id=check["key"],
            relation="blocked_by",
            target_id=slice_["id"],
        )
        assert unlinked["blocked_by"] == []


def test_a_guessed_tool_name_that_means_one_tool_answers_as_it(tmp_path):
    """WHY: `list_comments` was tried four times in the study and six in its
    acceptance run. The refusal named the tool; a name that only ever means
    one tool here can simply be that tool, as `issue` and `key` are
    `issue_id`."""
    assert not set(mcp_server.TOOL_ALIASES) & set(mcp_server.declared())
    assert set(mcp_server.TOOL_ALIASES.values()) <= set(mcp_server.declared())
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        key = made["issue"]["key"]
        server, _ = _server(app, made["sol"], profile="seat")
        said = _ok(server, "add_comment", issue_id=key, body="Reading it.")
        listed = _ok(server, "list_comments", issue_id=key)
        assert listed == _ok(server, "list_issue_comments", issue_id=key)
        assert [row["id"] for row in listed["items"]] == [said["id"]]
        # Refused as the tool it ran as, with that tool's example.
        wrong = _refused(server, "list_comments", issue_id=key, limit="many")
        assert wrong["next"]["tool"] == "list_issue_comments"
    # A session without the tool the name means answers the name as unknown.
    reader = mcp_server.build_server(
        AthenaClient(base_url="http://127.0.0.1:1", token="x"),
        scopes=frozenset({"read"}),
    )
    assert mcp_server.called_as(reader, "add_comment") == "add_comment"
    assert mcp_server.called_as(reader, "list_comments") == "list_issue_comments"
