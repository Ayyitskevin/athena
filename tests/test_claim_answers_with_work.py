"""The claim answers with the work (M2 of docs/plans/archive/MEASURED_SPEC.md).

WHY: per landed issue an Athena seat made ``get_issue`` and
``list_issue_comments`` 2.46 times, because ``claim_next_ready`` answered with
the lease alone: no body, nothing to go on. 14 of the 29 ``get_issue`` calls in
those runs came straight after a claim. A successful pickup, and a
``claim_issue`` that acquires, now answer with the issue's brief work context
under ``work``: the very object ``get_issue_work_context(brief=true)`` answers,
so the seat goes on from the claim's answer.

It is read inside ``athena-mcp`` (D90): the REST claim answers are what they
were. A renewal takes nothing new and reads nothing; a replay is a historical
receipt and reads nothing either. The answer stays within the tool's budget:
what does not fit of the work is cut where a seat can read it on, and a work
read that fails never turns a claim the seat now holds into a refusal.
"""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
import httpx
import pytest
from support import ADMIN, bootstrap, client_as, make_app, onboard_agent

from athena.mcp import results
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient

BODY = "## Goal\nCount the lockouts.\n\n## Success criteria\n- tests pass\n"


def _call(server, name: str, arguments: dict) -> tuple[dict, int]:
    """One tool call: the answer, and the characters a client receives for it
    (the compact JSON the protocol handler sends, F12)."""
    content, structured = asyncio.run(server.call_tool(name, arguments))
    (block,) = content
    answer = json.loads(block.text)
    assert answer == structured
    return answer, results.serialized_size(answer)


@pytest.fixture
def seat(tmp_path):
    app, _db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        project = client.post(
            "/projects", json={"name": "Tally", "key": "TAL"}, headers=ADMIN
        ).json()
        sol = onboard_agent(client)
        sol_id = sol["user"]["id"]

        def issue(title: str, body: str = BODY, priority: str = "high") -> dict:
            response = client.post(
                "/issues",
                json={
                    "title": title,
                    "body": body,
                    "priority": priority,
                    "project_id": project["id"],
                    "assignee_id": sol_id,
                },
                headers=ADMIN,
            )
            assert response.status_code == 201, response.text
            return response.json()

        rest = client_as(app, token=sol)
        server = mcp_server.build_server(
            AthenaClient(client=rest, run_id="m2-run"),
            profile=mcp_server.PROFILES["seat"],
        )
        yield {"server": server, "issue": issue, "rest": rest, "admin": client}


def test_a_pickup_answers_with_the_brief_work_context_so_no_read_follows(seat):
    server = seat["server"]
    picked_issue = seat["issue"]("Count lockouts")
    picked, picked_bytes = _call(server, "claim_next_ready", {})
    assert picked["claimed"] is True and picked["issue"]["id"] == picked_issue["id"]

    work = picked["work"]
    # The same object the brief read answers, read after the claim: one call
    # where the seat made two (the claim, then get_issue).
    brief, brief_bytes = _call(
        server,
        "get_issue_work_context",
        {"issue_id": picked_issue["id"], "brief": True},
    )
    assert work == brief
    # What the seat went on to read get_issue for is here: the body, the tag,
    # and the generation it holds.
    assert work["issue"]["description"]["text"] == BODY
    assert work["issue_etag"] == picked["issue_etag"]
    assert work["your_lease"]["generation"] == picked["lease"]["generation"]
    assert work["work_order"]["present"] == ["goal", "success_criteria"]
    # Measured: before M2 the seat read the lease, then the issue (get_issue).
    lease_alone = {key: value for key, value in picked.items() if key != "work"}
    _issue_answer, issue_bytes = _call(
        server, "get_issue", {"issue_id": picked_issue["id"]}
    )
    print(
        f"M2 claim -> work: 1 call, {picked_bytes} bytes (work {brief_bytes}); "
        f"before: 2 calls, {results.serialized_size(lease_alone)} + {issue_bytes}"
        " bytes"
    )
    assert picked_bytes <= mcp_server.response_budget("claim_next_ready")


def test_an_acquisition_answers_with_work_and_a_renewal_does_not(seat):
    server, rest = seat["server"], seat["rest"]
    row = seat["issue"]("Claim it directly")
    tag = rest.get(f"/issues/{row['id']}").headers["ETag"]
    taken, _ = _call(server, "claim_issue", {"issue_id": row["id"], "if_match": tag})
    assert taken["work"]["issue"]["id"] == row["id"]
    assert taken["work"]["your_lease"]["generation"] == taken["generation"]

    renewed, _ = _call(
        server,
        "claim_issue",
        {"issue_id": row["id"], "generation": taken["generation"]},
    )
    assert "work" not in renewed and renewed["generation"] == taken["generation"]


def test_a_replayed_claim_is_a_receipt_and_reads_no_work(seat):
    server, rest = seat["server"], seat["rest"]
    row = seat["issue"]("Claim it twice with one key")
    tag = rest.get(f"/issues/{row['id']}").headers["ETag"]
    arguments = {"issue_id": row["id"], "if_match": tag, "idempotency_key": "m2-k"}
    first, _ = _call(server, "claim_issue", arguments)
    again, _ = _call(server, "claim_issue", arguments)
    assert "work" in first
    assert again.pop("_replayed") is True and "work" not in again


def test_the_rest_claim_answers_are_unchanged(seat):
    """D90: agents reach Athena through MCP, and REST clients keep today's
    contract; the work is read by athena-mcp, not added to the REST answer."""
    rest = seat["rest"]
    first = seat["issue"]("Picked over REST")
    picked = rest.post("/issues/claim-next", json={})
    assert picked.status_code == 200, picked.text
    assert picked.json()["issue"]["id"] == first["id"]
    assert "work" not in picked.json()
    second = seat["issue"]("Claimed over REST")
    tag = rest.get(f"/issues/{second['id']}").headers["ETag"]
    claimed = rest.post(f"/issues/{second['id']}/claim", headers={"If-Match": tag})
    assert claimed.status_code == 201, claimed.text
    assert "work" not in claimed.json()


def test_a_long_description_is_cut_in_work_and_read_on_by_get_issue(seat):
    server, rest = seat["server"], seat["rest"]
    long_body = "".join(f"line {n} of the long task\n" for n in range(3_000))
    row = seat["issue"]("A long task", body=long_body)
    tag = rest.get(f"/issues/{row['id']}").headers["ETag"]
    taken, sent = _call(server, "claim_issue", {"issue_id": row["id"], "if_match": tag})
    assert sent <= mcp_server.response_budget("claim_issue")
    # The lease is whole; the work's description gave way, and says so.
    assert taken["holder_id"] and len(taken["generation"]) == 32
    description = taken["work"]["issue"]["description"]
    assert description["truncated"] is True
    mark = taken[results.TRUNCATED_KEY]["work.issue.description.text"]
    kept = len(description["text"])
    assert kept >= results.TEXT_FLOOR
    assert mark["next"] == {
        "tool": "get_issue",
        "arguments": {"issue_id": row["id"], "body_offset": kept},
    }
    # The named call reads on from exactly where the cut ended.
    rest_of_it, _ = _call(server, mark["next"]["tool"], mark["next"]["arguments"])
    assert rest_of_it["body"].startswith(long_body[kept : kept + 200])


def test_a_failed_work_read_leaves_the_claim_standing():
    """The claim is made before the work is read: a refused read is said in
    ``work`` with the call that makes it, never raised over a held lease."""
    lease = {
        "issue_id": 7,
        "holder_id": 2,
        "generation": "a" * 32,
        "active": True,
        "issue_etag": '"t"',
    }
    seen = []

    def respond(request):
        seen.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(201, json=lease)
        return httpx.Response(503, json={"detail": "busy", "code": "unavailable"})

    with httpx.Client(
        base_url="http://athena.test", transport=httpx.MockTransport(respond)
    ) as http:
        server = mcp_server.build_server(AthenaClient(client=http))
        taken, _ = _call(server, "claim_issue", {"issue_id": 7, "if_match": '"t"'})
    assert seen == [("POST", "/issues/7/claim"), ("GET", "/issues/7/work-context")]
    assert taken["generation"] == lease["generation"]
    assert taken["work"] == {
        "unread": "unavailable",
        "next": {
            "tool": "get_issue_work_context",
            "arguments": {"issue_id": 7, "brief": True},
            "hint": "the claim stands; this reads its work",
        },
    }


def _work(relates: int, description: str) -> dict:
    row = {"id": 1, "key": "TAL-1", "title": "t" * 60, "status": "open"}
    return {
        "issue": {"id": 9, "description": {"text": description, "truncated": False}},
        "dependencies": {
            group: {"items": [dict(row) for _ in range(relates)], "clipped": False}
            for group in ("open_blockers", "blocked_by", "blocks", "relates")
        },
    }


def test_the_work_gives_up_its_dependency_rows_before_its_description():
    answer = {"generation": "a" * 32, "work": _work(40, "d" * 3_000)}
    cuts = mcp_server._budget_cuts("claim_issue", answer, {})
    with results.budget(12_000):
        fitted = results.fit_object(
            answer, cuts, rest=mcp_server._budget_rest("claim_issue", answer, {})
        )
    assert results.serialized_size(fitted) <= 12_000
    work = fitted["work"]
    assert work["issue"]["description"]["text"] == "d" * 3_000
    assert work["dependencies"]["relates"]["clipped"] is True
    marks = fitted[results.TRUNCATED_KEY]
    assert marks["work.dependencies.relates.items"]["next"] == {
        "tool": "get_issue_work_context",
        "arguments": {"issue_id": 9, "brief": True},
    }
    assert fitted["generation"] == "a" * 32


def test_work_cut_by_shape_reads_on_by_the_brief_work_context():
    answer = {"generation": "a" * 32, "work": _work(1, "d")}
    rest = mcp_server._budget_rest("claim_next_ready", answer, {})
    assert rest(("work", "learnings"), 0) == {
        "tool": "get_issue_work_context",
        "arguments": {"issue_id": 9, "brief": True},
    }
    # Outside the work, the claim itself: nothing reads it on but itself.
    assert rest(("lease", "open_claim_handoff"), 0) is None
    # An answer without work (a renewal, nothing claimed) declares no cuts.
    assert mcp_server._budget_cuts("claim_issue", {"generation": "a"}, {}) == []
    assert mcp_server._budget_rest("claim_issue", {"generation": "a"}, {}) is None
