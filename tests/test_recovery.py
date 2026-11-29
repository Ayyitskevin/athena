"""What broke is told to the one it broke for (docs/plans/RECOVERY_SPEC.md).

WHY: a run that broke things on purpose. Two seats were killed mid-claim, the
server was stopped under a third for three minutes with a steer outstanding,
and new sessions with no memory were started for the dead ones. Recovery mostly
worked. Where it did not, something had broken and the one it broke for was not
told: a session holding a live claim read "nothing is asked of you", and every
call during the outage answered "[Errno 111] Connection refused". Each is held
here by the answer an agent actually gets.
"""

from __future__ import annotations

import asyncio
import json
import socket

from fastapi.testclient import TestClient
import httpx
from mcp.shared.memory import create_connected_server_and_client_session
from support import ADMIN, bearer, bootstrap, lapse_lease, make_app, onboard_agent

from athena.core import refusal_codes
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient


def _issue(client, title, **fields):
    made = client.post("/issues", json={"title": title, **fields}, headers=ADMIN)
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _claim(client, agent, issue_id, **body):
    tag = client.get(f"/issues/{issue_id}", headers=bearer(agent)).headers["ETag"]
    held = client.post(
        f"/issues/{issue_id}/claim",
        json=body,
        headers={**bearer(agent), "If-Match": tag},
    )
    assert held.status_code == 201, held.text
    return held.json()["generation"]


def _desk(client, agent):
    answer = client.get("/desk", headers=bearer(agent))
    assert answer.status_code == 200, answer.text
    return answer.json()


# ── R1: what you hold is on your desk ───────────────────────────────────────


def test_a_session_that_holds_a_claim_is_sent_to_it(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        held = _issue(client, "Half done", assignee_id=sol["user"]["id"])
        generation = _claim(client, sol, held)

        # The desk a new session reads: a claim an earlier session made.
        desk = _desk(client, sol)
        assert [row["issue_id"] for row in desk["work"]["leases"]["items"]] == [held]
        (move,) = desk["next"]
        assert move["tool"] == "get_issue_work_context"
        assert move["arguments"] == {"issue_id": held}
        assert move["why"].startswith(f"you hold issue #{held}: read it and go on")
        assert "yield_claim" in move["why"] and "complete_claim" in move["why"]
        assert not [m for m in desk["next"] if "nothing is asked" in m["why"]]

        # Put down, the desk says nothing is asked again.
        done = client.post(
            f"/issues/{held}/complete",
            json={"generation": generation},
            headers=bearer(sol),
        )
        assert done.status_code == 200, done.text
        (idle,) = _desk(client, sol)["next"]
        assert idle["tool"] == "wait_for_events"


def test_what_is_asked_comes_before_what_is_held_and_ready_work_after(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        held = _issue(client, "In hand", assignee_id=sol["user"]["id"])
        _issue(client, "Waiting its turn", assignee_id=sol["user"]["id"])
        _claim(client, sol, held)
        beat = client.put(
            "/agent-runs/heartbeat", json={"run_id": "steered"}, headers=bearer(sol)
        )
        assert beat.status_code == 200, beat.text
        steer = client.post(
            "/run-controls",
            json={"run_id": "steered", "kind": "steer", "payload": "Mind the README."},
            headers=ADMIN,
        )
        assert steer.status_code == 201, steer.text

        tools = [move["tool"] for move in _desk(client, sol)["next"]]
        assert tools == [
            "acknowledge_run_control",
            "get_issue_work_context",
            "claim_next_ready",
        ]


def test_a_lease_about_to_expire_has_one_move_not_two(clock, tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        held = _issue(client, "Short lease", assignee_id=sol["user"]["id"])
        _claim(client, sol, held, lease_seconds=300)
        moves = _desk(client, sol)["next"]
        assert [move["tool"] for move in moves] == ["claim_issue"]
        assert "expires in" in moves[0]["why"]


def test_a_lapsed_lease_is_not_called_held(clock, tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        held = _issue(client, "Lapsed", assignee_id=sol["user"]["id"])
        _claim(client, sol, held)
        lapse_lease(clock, db_file, held)
        whys = [move["why"] for move in _desk(client, sol)["next"]]
        assert any("lapsed" in why for why in whys)
        assert not any(why.startswith("you hold") for why in whys)


def test_the_idle_move_says_where_to_read_from_and_that_you_may_stop(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        (idle,) = _desk(client, sol)["next"]
        assert idle["tool"] == "wait_for_events"
        # No cursor yet: the first read starts at the beginning, said outright.
        assert idle["arguments"] == {"after": 0}
        assert "end the session" in idle["why"]
        assert "the desk keeps what arrives" in idle["why"]

        # Something Sol may read, and nothing for it to do.
        seen = _issue(client, "Already closed", assignee_id=sol["user"]["id"])
        closed = client.patch(f"/issues/{seen}", json={"status": "done"}, headers=ADMIN)
        assert closed.status_code == 200, closed.text
        latest = _desk(client, sol)["signals"]["latest_visible_event_id"]
        assert latest
        moved = client.post(
            "/desk/cursor", json={"after_id": latest}, headers=bearer(sol)
        )
        assert moved.status_code == 200, moved.text
        (idle,) = _desk(client, sol)["next"]
        assert idle["arguments"] == {"after": latest}


# ── R3: a server that cannot be reached says so ─────────────────────────────


def _wire(server, calls):
    async def run():
        async with create_connected_server_and_client_session(
            server._mcp_server  # noqa: SLF001 — the protocol server under test
        ) as session:
            return [await session.call_tool(name, args) for name, args in calls]

    return asyncio.run(run())


def _one(result) -> dict:
    assert result.isError is True
    (block,) = result.content
    return json.loads(block.text)


def _closed_port() -> int:
    """A local port nothing listens on: bound, read, and released."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_a_refused_connection_is_unreachable_and_says_nothing_was_applied():
    """The real thing, not a raised stand-in: the stand-in is what hid this.
    A refused connection is an httpx.ConnectError raised from the operating
    system's error, and the code read the bottom of that chain."""
    client = AthenaClient(
        client=httpx.Client(base_url=f"http://127.0.0.1:{_closed_port()}", timeout=5)
    )
    server = mcp_server.build_server(client)
    read, write = _wire(
        server,
        [
            ("get_issue", {"issue_id": 1}),
            ("comment_on_issue", {"issue_id": 1, "body": "still here"}),
        ],
    )
    for result in (read, write):
        failure = _one(result)
        assert failure["code"] == "athena_unreachable", failure
        assert failure["status_code"] is None
        assert failure["retry_after_seconds"] == 30
        assert "nothing was applied" in failure["detail"]
        assert "30 seconds" in failure["detail"]
        assert "Errno" not in failure["detail"]
    assert client.writes == 0  # a write that never left is not a write


def test_a_request_that_was_sent_and_not_answered_is_not_called_unreachable():
    def respond(request):
        try:
            raise TimeoutError("timed out")
        except TimeoutError as cause:
            raise httpx.ReadTimeout("no answer", request=request) from cause

    server = mcp_server.build_server(
        AthenaClient(
            client=httpx.Client(
                base_url="http://athena.test", transport=httpx.MockTransport(respond)
            )
        )
    )
    (result,) = _wire(server, [("comment_on_issue", {"issue_id": 1, "body": "x"})])
    failure = _one(result)
    assert failure["code"] == "athena_no_response"
    assert "retry_after_seconds" not in failure
    assert "may have applied" in failure["detail"]
    assert "ReadTimeout" in failure["detail"]


def test_the_two_codes_say_what_each_knows():
    unreachable = refusal_codes.MCP_REFUSAL_CODES["athena_unreachable"]
    unanswered = refusal_codes.MCP_REFUSAL_CODES["athena_no_response"]
    assert "nothing was applied" in unreachable.meaning
    assert "unknown" in unanswered.meaning
    assert unreachable.next is None and unanswered.next is None
