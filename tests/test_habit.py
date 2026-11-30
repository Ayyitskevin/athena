"""A tool takes what the agent is already holding (docs/plans/HABIT_SPEC.md).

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

from athena.aegis import run_state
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
        client=TestClient(app, headers=bearer(env["ATHENA_TOKEN"])), run_id="sol-run"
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

        comments = _refused(server, "list_comments", issue_id=1)
        assert comments["code"] == "unknown_tool"
        assert comments["closest"][0] == "list_issue_comments"
        assert "list_issue_comments" in comments["detail"]
        assert (
            "comment_on_issue" in _refused(server, "add_comment", body="x")["closest"]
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
        _ok(server, "claim_issue", issue_id=number, if_match=tag)
        resumed = _ok(server, "resume_claim_handoff", issue_id=number)
        assert resumed["state"] == "resumed"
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
