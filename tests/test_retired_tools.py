"""Tools retired from every listing, and the tool log (operator specification
O3.2, O3.3, D71).

Twenty-two tools that duplicated another or that no agent could reach left the
server. A retired name with one replacement is answered as it where the session
carries it; any other call of a retired name answers ``retired`` and what to
use. The query and embed vocabularies, two of them, are resources now. And
athena-mcp names the tool behind each request, so the request log reads which
tools were called.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from fastapi.testclient import TestClient
from pydantic import AnyUrl

from athena.core import parked
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient
from support import (
    ADMIN,
    bootstrap,
    make_app,
    mcp_server_for,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

#: What `full` lists on a default install (the spec's bar: at most 110).
FULL_LISTED = 108


def _admin_server(app) -> Any:
    """The server athena-mcp builds for an unscoped caller: scopes and parked
    subsystems from one whoami, as main() reads them."""
    client = AthenaClient(client=TestClient(app, headers=ADMIN), run_id="retired")
    found = mcp_server.probe(client)
    return mcp_server.build_server(client, scopes=found.scopes, parked=found.parked)


def _calls(server, *calls: tuple[str, dict[str, Any]]) -> list[tuple[dict, bool]]:
    async def play():
        async with mcp_sessions(server) as (session,):
            out = []
            for name, arguments in calls:
                result = await session.call_tool(name, arguments)
                (block,) = result.content
                out.append((json.loads(block.text), bool(result.isError)))
            return out

    return run_agents(play())


def test_the_retired_tools_are_gone_and_each_says_what_to_use():
    declared = set(mcp_server.declared())
    assert len(declared) == 126
    assert not declared & set(mcp_server.RETIRED_TOOLS)
    assert len(mcp_server.RETIRED_TOOLS) == 22
    for name, target in mcp_server.TOOL_ALIASES.items():
        assert target in declared, (name, target)
    # Every retired name an alias answers points at the same tool its
    # `instead` names first, so the two answers never disagree.
    for name, instead in mcp_server.RETIRED_TOOLS.items():
        if name in mcp_server.TOOL_ALIASES:
            assert instead.startswith(mcp_server.TOOL_ALIASES[name]), name
    # No parked subsystem names a tool that no longer exists.
    assert parked.tools_of(parked.SUBSYSTEMS) <= declared


def test_full_lists_at_most_110_tools_on_a_default_install(tmp_path, monkeypatch):
    from athena import config

    monkeypatch.setattr(config, "UNPARK", "")
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        listed = asyncio.run(_admin_server(app).list_tools())
    assert len(listed) == FULL_LISTED <= 110


def test_a_retired_name_with_a_replacement_answers_as_it(tmp_path, caplog):
    app, _ = make_app(tmp_path)
    caplog.set_level(logging.INFO, logger="athena.request")
    with TestClient(app) as client:
        bootstrap(client)
        server = _admin_server(app)
        caplog.clear()
        started = time.monotonic()
        (desk, refused), (events, events_refused), (issues, wrong) = _calls(
            server,
            ("whoami", {}),
            ("recent_events", {}),
            ("list_issues", {"status": "open"}),
        )
        elapsed = time.monotonic() - started
    assert not refused and desk["identity"]["id"] == 1
    # recent_events never waited: answered as wait_for_events with wait=0,
    # not its default of 25 seconds.
    assert not events_refused and "events" in events and "wait" not in events
    assert elapsed < 10
    # Answered as search_work, whose arguments it does not share: the refusal
    # names the tool that ran and what it takes.
    assert wrong and issues["code"] == "invalid_arguments"
    assert issues["valid_arguments"] == ["cursor", "limit", "q"]
    assert issues["next"]["tool"] == "search_work"
    # The tool log names the tool that ran (O3.3).
    tools = [
        record.getMessage().split(" tool=")[1].split(" ")[0]
        for record in caplog.records
        if record.name == "athena.request"
    ]
    assert "my_desk" in tools and "wait_for_events" in tools
    assert "whoami" not in tools and "recent_events" not in tools


def test_a_retired_name_without_one_says_what_to_use(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        server = _admin_server(app)
        (bulk, refused), (kill, kill_refused) = _calls(
            server,
            ("mark_notifications_read", {}),
            ("request_worker_kill", {"worker_id": 1}),
        )
    assert refused and bulk["code"] == "retired"
    assert bulk["retired"] == "mark_notifications_read"
    assert "mark_notification_read" in bulk["instead"]
    assert bulk["instead"] in bulk["detail"]
    assert kill_refused and kill["code"] == "retired"
    assert "create_run_control" in kill["instead"]


def test_a_session_without_the_replacement_is_told_it_is_retired(tmp_path):
    # A seat does not carry `search`, so `search_workspace` cannot be answered
    # as it: the seat is told the name is retired and what replaced it.
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client, profile="seat")
        server = mcp_server_for(app, sol, run_id="sol-retired")
        listed = {tool.name for tool in asyncio.run(server.list_tools())}
        assert "search" not in listed
        ((answer, refused),) = _calls(server, ("search_workspace", {"query": "x"}))
    assert refused and answer["code"] == "retired"
    assert answer["instead"] == "search"


def test_the_query_and_embed_vocabularies_are_resources(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        server = _admin_server(app)
        expected = {
            "athena://help/query": client.get(
                "/issues/query/help", headers=ADMIN
            ).json(),
            "athena://help/embeds": client.get("/embeds/help", headers=ADMIN).json(),
        }

        async def play():
            async with mcp_sessions(server) as (session,):
                listed = {
                    str(r.uri) for r in (await session.list_resources()).resources
                }
                read = {}
                for uri in expected:
                    (content,) = (await session.read_resource(AnyUrl(uri))).contents
                    read[uri] = (content.mimeType, json.loads(content.text))
                return listed, read

        listed, read = run_agents(play())
    assert set(expected) <= listed
    for uri, body in expected.items():
        assert read[uri] == ("application/json", body)
