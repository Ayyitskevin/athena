"""An answer's ``next`` names only tools the session that reads it carries.

WHY: Athena writes each ``next`` for a seat: the desk's first move for ready
work is ``claim_next_ready``, and a refused write is sent to ``claim_issue``.
That held while every profile was built on the seat's. The operator's is not:
an operator reads, decides and steps in, and does not claim. Run against a
live server, an operator's desk still said to call ``claim_next_ready``, and
that call is refused as not in the session. The same was true of a token whose
scopes leave a tool out.

The contract pinned here:

* over MCP, a ``next`` that names a tool the session does not carry is null,
  and a list of them (the desk's) loses that entry, at any depth of an answer;
* a refusal's ``next`` follows the same rule;
* nothing else changes: a seat is still sent to ``claim_next_ready``, a list's
  own ``next`` (an offset, or the same tool) is kept, and a row that only
  records a tool's name is data, not a pointer.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
import pytest
from support import (
    ADMIN,
    make_app,
    bootstrap,
    mcp_server_for,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaError


def _call(server, tool: str, arguments: dict[str, Any] | None = None) -> Any:
    async def call() -> Any:
        async with mcp_sessions(server) as (session,):
            return await session.call_tool(tool, arguments or {})

    (block,) = run_agents(call()).content
    return json.loads(block.text)


def _pointed_at(value: Any) -> set[str]:
    """Every tool a ``next`` names, anywhere in ``value``."""
    if isinstance(value, list):
        return set().union(*map(_pointed_at, value))
    if not isinstance(value, dict):
        return set()
    found = set().union(*map(_pointed_at, value.values()))
    steps = value.get("next")
    for step in steps if isinstance(steps, list) else [steps]:
        if isinstance(step, dict) and "tool" in step:
            found.add(step["tool"])
    return found


@pytest.fixture
def office(tmp_path):
    """An operator and a seat, each handed an open issue it could claim; the
    operator's has been edited once."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        operator = onboard_agent(client, email="op@e.com", name="Op", scopes=("admin",))
        seat = onboard_agent(client, email="sol@e.com", name="Sol")
        issues = []
        for agent in (operator, seat):
            made = client.post("/issues", json={"title": "Budgets"}, headers=ADMIN)
            assert made.status_code == 201, made.text
            issues.append(made.json()["id"])
            handed = client.post(
                f"/issues/{issues[-1]}/delegate",
                json={"user_id": agent["user"]["id"]},
                headers=ADMIN,
            )
            assert handed.status_code in (200, 201), handed.text
        edited = client.patch(
            f"/issues/{issues[0]}", json={"body": "Cap each budget."}, headers=ADMIN
        )
        assert edited.status_code == 200, edited.text
        yield (
            mcp_server_for(app, operator, run_id="operator", profile="operator"),
            mcp_server_for(app, seat, run_id="seat", profile="seat"),
            issues[0],
        )


def test_an_operators_desk_does_not_say_to_claim_and_a_seats_does(office):
    operator, seat, _ = office
    carried = mcp_server.PROFILES["operator"]
    assert "claim_next_ready" not in carried

    desk = _call(operator, "my_desk")
    # The work is still shown: only the move the session cannot make is gone.
    assert desk["work"]["ready"]["items"]
    assert isinstance(desk["next"], list)
    assert "claim_next_ready" not in {move["tool"] for move in desk["next"]}
    assert _pointed_at(desk) <= carried

    seats = _call(seat, "my_desk")
    assert "claim_next_ready" in {move["tool"] for move in seats["next"]}


def test_a_refusal_does_not_send_an_operator_to_a_tool_it_lacks(office):
    operator, seat, issue_id = office
    spent = AthenaError(
        method="POST",
        path=f"/issues/{issue_id}/comments",
        status_code=429,
        detail="the agent's budget is spent",
        code="agent_budget_exhausted",
        body={
            "detail": "the agent's budget is spent",
            "code": "agent_budget_exhausted",
        },
    )
    to_seat = mcp_server.tool_failure_for(seat, "comment_on_issue", spent)
    assert to_seat["next"]["tool"] == "yield_claim"

    to_operator = mcp_server.tool_failure_for(operator, "comment_on_issue", spent)
    assert to_operator["next"] is None
    # What was refused, and why, is all still said.
    assert {key: to_operator[key] for key in ("code", "detail", "status_code")} == {
        key: to_seat[key] for key in ("code", "detail", "status_code")
    }


def test_only_a_next_that_names_a_tool_the_session_lacks_is_dropped(office):
    operator, seat, _ = office
    away = {"tool": "claim_issue", "arguments": {"issue_id": 1}, "hint": "claim it"}
    here = {"tool": "get_issue", "arguments": {"issue_id": 1}, "hint": "read it"}
    answer = {
        "next": [away, here],
        "items": [
            {"id": 1, "next": away},
            {"id": 2, "next": here},
            # A row that records which tool was called is data.
            {"tool": "claim_issue", "calls": 3},
        ],
        "_truncated": {"items": {"total_items": 9, "next": away}},
        "page": {"next": {"offset": 20}},
        "unknown": {"next": {"tool": "not_a_tool_of_athena", "arguments": {}}},
    }
    assert mcp_server._next_carried(operator, answer) == {
        "next": [here],
        "items": [
            {"id": 1, "next": None},
            {"id": 2, "next": here},
            {"tool": "claim_issue", "calls": 3},
        ],
        "_truncated": {"items": {"total_items": 9, "next": None}},
        "page": {"next": {"offset": 20}},
        "unknown": {"next": {"tool": "not_a_tool_of_athena", "arguments": {}}},
    }
    # A seat carries both tools, and its answer is what it was.
    assert mcp_server._next_carried(seat, answer) == answer


def test_an_edit_in_the_history_leads_an_operator_to_its_prior_text(office):
    """The history names ``get_issue_prior_text`` for an edit's earlier words,
    so a profile that reads the history carries it."""
    operator, _, issue_id = office
    assert {"get_issue_history", "get_issue_prior_text"} <= mcp_server.PROFILES[
        "operator"
    ]
    history = _call(operator, "get_issue_history", {"issue_id": issue_id})
    assert "get_issue_prior_text" in _pointed_at(history), history
    assert _pointed_at(history) <= mcp_server.PROFILES["operator"]
