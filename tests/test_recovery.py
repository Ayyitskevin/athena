"""What broke is told to the one it broke for (docs/plans/archive/RECOVERY_SPEC.md).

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

from athena.aegis import fleet_attention, run_state
from athena.core import db, refusal_codes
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
        # No cursor yet: the wait starts at the newest event this desk saw. From
        # 0 it replayed the whole trail, page by page, before it ever waited.
        newest = _desk(client, sol)["signals"]["latest_visible_event_id"]
        assert idle["arguments"] == {"after": newest or 0}
        read = client.get(
            "/events", params={**idle["arguments"], "wait": 0}, headers=bearer(sol)
        )
        assert read.status_code == 200 and read.json()["events"] == []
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
            server._mcp_server  # the protocol server under test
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


# ── R2: an instruction that was not read is not lost quietly ────────────────


def _steered(client, agent, run_id="steered", **fields):
    """A run the agent has reported under, and a steer the operator sends it."""
    beat = client.put(
        "/agent-runs/heartbeat", json={"run_id": run_id}, headers=bearer(agent)
    )
    assert beat.status_code == 200, beat.text
    made = client.post(
        "/run-controls",
        json={
            "run_id": run_id,
            "kind": "steer",
            "payload": "Mind the README.",
            **fields,
        },
        headers=ADMIN,
    )
    assert made.status_code == 201, made.text
    return made.json()


def _card(db_file):
    """The attention card's signals, as the dashboard reads them."""
    conn = db.connect(db_file)
    try:
        card = fleet_attention.needs_you(conn)
    finally:
        conn.close()
    return {signal["key"]: signal for signal in card["signals"]}


def _unread_rows(client):
    ranked = client.get(
        "/attention/ranking", params={"signals": "run_control_unread"}, headers=ADMIN
    )
    assert ranked.status_code == 200, ranked.text
    return ranked.json()["items"]


def test_a_control_acknowledged_in_time_is_answered_after_its_expiry(clock, tmp_path):
    """WHY: a seat acknowledged a steer in seven seconds, did what it asked,
    and came back after a long outage to say so. "control has expired"."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        steer = _steered(client, sol)
        acknowledged = client.post(
            f"/run-controls/{steer['id']}/acknowledge", json={}, headers=bearer(sol)
        )
        assert acknowledged.status_code == 200, acknowledged.text
        clock.pass_expiry(steer["expires_at"].replace("T", " ").rstrip("Z"))

        done = client.post(
            f"/run-controls/{steer['id']}/complete",
            json={"summary": "the README line is in the commit"},
            headers=bearer(sol),
        )
        assert done.status_code == 200, done.text
        assert done.json()["state"] == "completed"
        assert done.json()["result_summary"] == "the README line is in the commit"
        # Once is once: the settled control is not settled again.
        again = client.post(
            f"/run-controls/{steer['id']}/decline",
            json={"reason": "changed my mind"},
            headers=bearer(sol),
        )
        assert again.status_code == 409, again.text
        # A receipt is not "unread", so the sender was never told it was.
        assert _card(db_file)["unread_run_controls"]["count"] == 0


def test_a_control_acknowledged_in_time_can_be_declined_after_its_expiry(
    clock, tmp_path
):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        steer = _steered(client, sol)
        client.post(
            f"/run-controls/{steer['id']}/acknowledge", json={}, headers=bearer(sol)
        )
        clock.pass_expiry(steer["expires_at"].replace("T", " ").rstrip("Z"))
        declined = client.post(
            f"/run-controls/{steer['id']}/decline",
            json={"reason": "the work was already pushed"},
            headers=bearer(sol),
        )
        assert declined.status_code == 200, declined.text
        assert declined.json()["state"] == "declined"


def test_a_control_that_expired_unread_is_told_to_its_sender_not_delivered_late(
    clock, tmp_path
):
    """WHY: a steer's lifetime ended while the server was down. It was on no
    desk and rode on no answer; the seat found it by luck fourteen minutes
    later. The operator's attention card said nothing at all."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        steer = _steered(client, sol)
        assert _card(db_file)["unread_run_controls"]["count"] == 0  # still live
        assert _card(db_file)["open_run_controls"]["count"] == 1
        clock.pass_expiry(steer["expires_at"].replace("T", " ").rstrip("Z"))

        # The sender is told: on the card, and as a row with somewhere to go.
        card = _card(db_file)
        assert card["open_run_controls"]["count"] == 0
        unread = card["unread_run_controls"]
        assert unread["count"] == 1 and unread["label"] == (
            "Run controls that expired unread"
        )
        (row,) = _unread_rows(client)
        assert row["source_kind"] == "run_control" and row["source_id"] == steer["id"]
        assert row["severity"] == "high" and row["next_action"] == "operator-link"
        assert row["owner_name"] == "Sol"
        assert "expired unread" in row["reason"]

        # The agent is not: nothing on its desk, and an answer is refused in
        # words that say why and that the sender knows.
        desk = _desk(client, sol)
        assert desk["asks"]["run_controls"]["items"] == []
        for path, body in (
            ("acknowledge", {}),
            ("complete", {"summary": "did it anyway"}),
            ("decline", {"reason": "too late"}),
        ):
            late = client.post(
                f"/run-controls/{steer['id']}/{path}", json=body, headers=bearer(sol)
            )
            assert late.status_code == 409, (path, late.text)
            detail = late.json()["detail"]
            assert "not delivered late" in detail and "send it again" in detail, path

        # Sent again, the old one is no longer anyone's to be told about, and
        # the new one is read on the seat's next answer.
        again = _steered(client, sol)
        assert again["id"] != steer["id"]
        assert _card(db_file)["unread_run_controls"]["count"] == 0
        assert _unread_rows(client) == []
        (asked,) = _desk(client, sol)["asks"]["run_controls"]["items"]
        assert asked["id"] == again["id"]


def test_the_operator_reads_the_unread_control_in_words(clock, tmp_path):
    from support import login

    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        steer = _steered(client, sol)
        clock.pass_expiry(steer["expires_at"].replace("T", " ").rstrip("Z"))
        login(client, "a@e.com")
        page = client.get("/aegis/dashboard")
        assert page.status_code == 200, page.text
        text = " ".join(page.text.split())
        assert "Run controls that expired unread" in text
        assert "Run control, not read" in text
        assert "A steer to Sol was not read: it expired at" in text
        assert "Send it again" in text


def test_an_unread_control_outside_the_window_is_no_longer_shown(clock, tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        steer = _steered(client, sol)
        clock.pass_expiry(steer["expires_at"].replace("T", " ").rstrip("Z"))
        assert _card(db_file)["unread_run_controls"]["count"] == 1
        clock.advance(hours=25)
        assert _card(db_file)["unread_run_controls"]["count"] == 0
        assert _unread_rows(client) == []


# ── R4: waiting has an age ──────────────────────────────────────────────────


def _ask(client, agent, issue_id, question="Raise or clamp above 100?"):
    generation = _claim(client, agent, issue_id)
    yielded = client.post(
        f"/issues/{issue_id}/yield",
        json={
            "generation": generation,
            "reason": "needs_input",
            "attempted_work": "wrote the function up to the undecided case",
            "evidence": ["pytest -q: 12 passed"],
            "blocking_question": question,
            "resume_instructions": "apply the answer and close",
        },
        headers=bearer(agent),
    )
    assert yielded.status_code == 201, yielded.text
    return yielded.json()


def _questions(db_file):
    conn = db.connect(db_file)
    try:
        return run_state.open_questions(conn, actor=None, with_answers=True)["items"]
    finally:
        conn.close()


def _dashboard(client):
    page = client.get("/aegis/dashboard")
    assert page.status_code == 200, page.text
    return " ".join(page.text.split())


def test_a_question_asked_again_unanswered_keeps_its_first_time(clock, tmp_path):
    """WHY: a seat resumed its own unanswered question to act on a late steer
    and asked it again. The operator's row for a question twelve minutes old
    then read as asked that minute."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue_id = _issue(client, "Discount", assignee_id=sol["user"]["id"])
        _ask(client, sol, issue_id)
        (first,) = _questions(db_file)
        asked_at = first["asked_at"]

        clock.advance(minutes=12)
        # The asker picks its own question up again before any answer: the
        # claim leaves it open on the operator's list (D91), and the yield
        # that asks again replaces it.
        generation = _claim(client, sol, issue_id)
        (still,) = _questions(db_file)
        assert still["handoff_token"] == first["handoff_token"]
        again = client.post(
            f"/issues/{issue_id}/yield",
            json={
                "generation": generation,
                "reason": "needs_input",
                "attempted_work": "added the README line meanwhile",
                "evidence": ["pytest -q: 12 passed"],
                "blocking_question": "Raise or clamp above 100?",
                "resume_instructions": "apply the answer and close",
            },
            headers=bearer(sol),
        )
        assert again.status_code == 201, again.text

        (question,) = _questions(db_file)
        assert question["handoff_token"] != first["handoff_token"]  # the new handoff
        assert question["asked_at"] == asked_at  # the first time it was asked
        assert question["waiting_seconds"] >= 12 * 60

        # A person answers, and the agent asks something new: a new question.
        clock.advance(minutes=1)
        answer = client.post(
            f"/issues/{issue_id}/comments", json={"body": "Raise."}, headers=ADMIN
        )
        assert answer.status_code == 201, answer.text
        generation = _claim(client, sol, issue_id)
        assert _questions(db_file) == []  # answered: its claim resumed it
        clock.advance(minutes=3)
        later = client.post(
            f"/issues/{issue_id}/yield",
            json={
                "generation": generation,
                "reason": "needs_input",
                "attempted_work": "raised above 100",
                "evidence": ["pytest -q: 14 passed"],
                "blocking_question": "And exactly 100?",
                "resume_instructions": "apply the answer and close",
            },
            headers=bearer(sol),
        )
        assert later.status_code == 201, later.text
        (fresh,) = _questions(db_file)
        assert fresh["asked_at"] > asked_at
        assert fresh["waiting_seconds"] < 60


def test_the_operators_rows_say_how_long(clock, tmp_path):
    from support import login

    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue_id = _issue(client, "Discount", assignee_id=sol["user"]["id"])
        _ask(client, sol, issue_id)
        clock.advance(minutes=12)
        login(client, "a@e.com")
        # The Now queue's row, and the questions panel's.
        assert "UTC (12m ago)" in _dashboard(client)
        panel = " ".join(client.get("/admin/agents").text.split())
        assert "Sol asked" in panel and "UTC (12m ago)" in panel


def test_a_missed_check_in_says_when_the_last_one_was_and_what_frees_the_issue(
    clock, tmp_path
):
    """WHY: "Held by Sol: missed its check-in: the last one is overdue" told the
    operator neither how long ago nor what to do about a session that had died."""
    from support import login

    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue_id = _issue(client, "Format price", assignee_id=sol["user"]["id"])
        tag = client.get(f"/issues/{issue_id}", headers=bearer(sol)).headers["ETag"]
        run = {"X-Athena-Run": "mcp-dead"}
        held = client.post(
            f"/issues/{issue_id}/claim",
            json={},
            headers={**bearer(sol), "If-Match": tag, **run},
        )
        assert held.status_code == 201, held.text
        beat = client.put(
            "/agent-runs/heartbeat", json={"run_id": "mcp-dead"}, headers=bearer(sol)
        )
        assert beat.status_code == 200, beat.text
        clock.advance(minutes=4)  # the session is gone; the lease has 26 left

        login(client, "a@e.com")
        text = _dashboard(client)
        assert "Held by Sol: no check-in since" in text
        assert "UTC (4m ago); its session may have ended" in text
        assert "The lease runs until" in text
        assert "release it on the issue page to free the issue now" in text
        assert "missed its check-in" not in text


def test_an_answered_question_says_when_its_asker_was_last_there(clock, tmp_path):
    """WHY: the operator answered after every session had ended. The row said
    "Nothing to do until the agent resumes", and nothing on whether one would."""
    from support import login

    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue_id = _issue(client, "Discount", assignee_id=sol["user"]["id"])
        beat = client.put(
            "/agent-runs/heartbeat", json={"run_id": "mcp-gone"}, headers=bearer(sol)
        )
        assert beat.status_code == 200, beat.text
        _ask(client, sol, issue_id)
        clock.advance(minutes=6)
        answer = client.post(
            f"/issues/{issue_id}/comments", json={"body": "Raise."}, headers=ADMIN
        )
        assert answer.status_code == 201, answer.text

        login(client, "a@e.com")
        text = _dashboard(client)
        assert "answered, waiting on the agent (Sol last checked in" in text
        assert "UTC (6m ago)): Sol asks:" in text


def test_an_asker_that_never_checked_in_is_said_so(clock, tmp_path):
    from support import login

    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        issue_id = _issue(client, "Discount", assignee_id=sol["user"]["id"])
        _ask(client, sol, issue_id)
        client.post(
            f"/issues/{issue_id}/comments", json={"body": "Raise."}, headers=ADMIN
        )
        login(client, "a@e.com")
        assert (
            "answered, waiting on the agent (Sol has never checked in)"
            in _dashboard(client)
        )
