"""Five subsystems are parked by default (operator specification O3.1, D70).

The rest of the suite serves them again (conftest sets ``ATHENA_UNPARK=all``) so
their code stays tested for the review cycle they are kept. These tests set the
default back and check what a fresh install does: each parked route answers 410
with what to use instead and does no work, the MCP listing leaves their tools
out, their loops do not start, the cockpit stops linking to them, and
``ATHENA_UNPARK`` serves them again.
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3

from fastapi.testclient import TestClient
import pytest

from athena import agent_openapi, config
from athena.aegis import fleet_attention
from athena.core import db, parked, users
from athena.main import create_app
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient
from support import (
    ADMIN,
    bootstrap,
    events,
    login,
    make_app,
    mcp_sessions,
    run_agents,
)

#: One API route of each subsystem, and one page where it has pages.
API_ROUTES = {
    "automation": ("GET", "/automation/rules"),
    "webhooks": ("GET", "/webhooks"),
    "graph": ("GET", "/issues/1/graph"),
    "saved_filters": ("GET", "/filters"),
    "sprints": ("GET", "/projects/1/sprints"),
}
PAGES = {
    "automation": "/admin/automation",
    "webhooks": "/admin/webhooks",
    "graph": "/aegis/issues/1/graph",
    "saved_filters": "/aegis/filters",
    "sprints": "/aegis/projects/1/sprints",
}
#: Words that mark a route as one of the parked subsystems'.
SUBSYSTEM_WORDS = re.compile(
    r"automation|webhook|filters|sprint|timeline|graph|related|mention"
)


@pytest.fixture
def parked_default(monkeypatch):
    """What a fresh install runs with: ATHENA_UNPARK unset."""
    monkeypatch.setattr(config, "UNPARK", "")


def _issue(client: TestClient) -> int:
    response = client.post("/issues", json={"title": "Parked?"}, headers=ADMIN)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_the_setting_names_what_is_served_again(monkeypatch):
    monkeypatch.setattr(config, "UNPARK", "")
    assert parked.unparked() == frozenset()
    assert parked.parked_now() == tuple(parked.SUBSYSTEMS)
    monkeypatch.setattr(config, "UNPARK", " graph , sprints")
    assert parked.unparked() == {"graph", "sprints"}
    assert parked.parked_now() == ("automation", "webhooks", "saved_filters")
    monkeypatch.setattr(config, "UNPARK", "all")
    assert parked.parked_now() == ()
    # A typo parks; it never serves more than was named.
    monkeypatch.setattr(config, "UNPARK", "sprint,automations")
    assert parked.parked_now() == tuple(parked.SUBSYSTEMS)
    with pytest.raises(KeyError):
        parked.is_parked("labels")


def test_every_route_of_a_parked_subsystem_is_parked_and_no_other(
    tmp_path, parked_default
):
    # WHY: the route list in core/parked.py is written by hand. A route added
    # to a parked subsystem and missed here would serve while its siblings
    # refuse; a pattern too wide would refuse a route nobody parked.
    app, _ = make_app(tmp_path)
    caught: dict[str, set[str]] = {name: set() for name in parked.SUBSYSTEMS}
    for context in agent_openapi.route_contexts(app):
        path = getattr(getattr(context, "route", context), "path", None)
        if not path:
            continue
        name = parked.route_subsystem(re.sub(r"\{[^}]+\}", "7", path))
        assert (name is not None) == bool(SUBSYSTEM_WORDS.search(path)), path
        if name is not None:
            caught[name].add(path)
    assert all(caught.values()), caught
    # Every parked tool is a declared one.
    assert parked.tools_of(parked.SUBSYSTEMS) <= set(mcp_server.declared())


def test_a_parked_route_answers_410_with_what_to_use_instead(tmp_path, parked_default):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        for name, (method, path) in API_ROUTES.items():
            response = client.request(method, path, headers=ADMIN)
            assert response.status_code == 410, (path, response.text)
            body = response.json()
            assert body["code"] == "parked" and body["parked"] == name
            assert body["instead"] == parked.SUBSYSTEMS[name].instead
            assert f"ATHENA_UNPARK={name}" in body["detail"]
        # Answered before identity: the same for an existing issue and a
        # missing one, and for nobody at all, so it tells nothing about either.
        issue = _issue(client)
        here = client.get(f"/issues/{issue}/graph", headers=ADMIN)
        missing = client.get("/issues/999/graph", headers=ADMIN)
        anonymous = client.get(f"/issues/{issue}/graph")
        assert here.json() == missing.json() == anonymous.json()
        assert here.status_code == missing.status_code == anonymous.status_code == 410


def test_a_parked_write_does_nothing(tmp_path, parked_default):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        before = len(events(db_file))
        rule = {
            "name": "triage",
            "trigger_verb": "created",
            "action_type": "comment",
            "action_params": {"body": "thanks"},
        }
        response = client.post(
            "/automation/rules",
            json=rule,
            headers={**ADMIN, "Idempotency-Key": "parked-rule-1"},
        )
        assert response.status_code == 410
        assert len(events(db_file)) == before
    conn = sqlite3.connect(db_file)
    try:
        assert conn.execute("SELECT COUNT(*) FROM automation_rules").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM idempotency_keys").fetchone() == (0,)
    finally:
        conn.close()


def test_a_parked_page_answers_inside_the_shell(tmp_path, parked_default):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        login(client, "a@e.com")
        for name, path in PAGES.items():
            response = client.get(path)
            assert response.status_code == 410, path
            assert response.headers["content-type"].startswith("text/html")
            page = response.text
            assert "<h1>Parked</h1>" in page and 'data-refused="410"' in page
            assert f"{name.replace('_', ' ')} is parked on this Athena" in page
            # The way back never leads to another parked page.
            back = re.search(r'<a href="([^"]+)" class="muted">← Back</a>', page)
            assert back is not None and parked.route_subsystem(back[1]) is None
        # htmx swaps the fragment alone into the page it is on.
        fragment = client.get("/aegis/filters", headers={"HX-Request": "true"})
        assert fragment.status_code == 410
        assert fragment.text.startswith('<div class="error">saved filters is parked')


def test_unparking_by_name_serves_that_subsystem_again(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UNPARK", "automation")
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        assert client.get("/automation/rules", headers=ADMIN).status_code == 200
        assert client.get("/webhooks", headers=ADMIN).status_code == 410
        assert client.get("/users/me", headers=ADMIN).json()["parked"] == [
            "webhooks",
            "graph",
            "saved_filters",
            "sprints",
        ]
        # Read per request: no restart of the app is needed to see a change.
        monkeypatch.setattr(config, "UNPARK", "all")
        assert client.get("/webhooks", headers=ADMIN).status_code == 200
        assert client.get("/users/me", headers=ADMIN).json()["parked"] == []


def test_parked_loops_do_not_start(tmp_path, monkeypatch, parked_default):
    monkeypatch.setattr(config, "WEBHOOK_DELIVERY_ENABLED", True)
    monkeypatch.setattr(config, "AUTOMATION_ENABLED", True)
    with TestClient(create_app(tmp_path / "parked.db")) as client:
        assert client.app.state.background.state == "disabled"
    monkeypatch.setattr(config, "UNPARK", "automation")
    with TestClient(create_app(tmp_path / "served.db")) as client:
        loops = client.app.state.background
        assert loops.state == "running"
        assert [name for name, loop in loops._loops.items() if loop] == ["automation"]


def _session_server(app) -> mcp_server.FastMCP:
    """The server ``athena-mcp`` builds at startup (``main()``): one whoami
    decides its scopes and what it leaves out as parked. The actor header is
    not scope-limited, so only parking hides anything."""
    client = AthenaClient(client=TestClient(app, headers=ADMIN), run_id="parked")
    found = mcp_server.probe(client)
    return mcp_server.build_server(client, scopes=found.scopes, parked=found.parked)


def test_an_mcp_session_leaves_parked_tools_out(tmp_path, monkeypatch, parked_default):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        server = _session_server(app)
        listed = {tool.name for tool in asyncio.run(server.list_tools())}
        hidden = parked.tools_of(parked.SUBSYSTEMS)
        assert len(hidden) == 18 and not listed & hidden
        assert len(listed) == len(mcp_server.declared()) - len(hidden)

        async def play():
            async with mcp_sessions(server) as (session,):
                return await session.call_tool("list_sprints", {"project_id": 1})

        result = run_agents(play())
        assert result.isError
        answer = json.loads(result.content[0].text)
        assert answer["code"] == "parked" and answer["parked"] == "sprints"
        assert answer["instead"] == parked.SUBSYSTEMS["sprints"].instead
        assert "ATHENA_UNPARK=sprints" in answer["detail"]

        # Served again, a new session lists them again.
        monkeypatch.setattr(config, "UNPARK", "sprints")
        listed = {tool.name for tool in asyncio.run(_session_server(app).list_tools())}
        assert parked.tools_of(["sprints"]) <= listed
        assert not listed & parked.tools_of(["automation", "graph"])


def test_a_probe_that_cannot_read_parking_leaves_nothing_out():
    # Fail open, as the scopes do (an older Athena says nothing of parking,
    # an unreachable one says nothing at all): the REST answer is the boundary.
    class OldAthena:
        def whoami(self):
            return {"scopes": ["read"]}

    class Unreachable:
        def whoami(self):
            raise OSError("connection refused")

    assert mcp_server.probe(OldAthena()) == mcp_server.Probe(frozenset({"read"}), ())
    assert mcp_server.probe(Unreachable()) == mcp_server.Probe(None, ())


def test_the_cockpit_stops_linking_to_parked_pages(tmp_path, monkeypatch):
    links = (
        'href="/admin/automation"',
        'href="/admin/webhooks"',
        'href="/aegis/filters"',
    )
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        login(client, "a@e.com")
        issue = _issue(client)
        project = client.post(
            "/projects", json={"name": "Park", "key": "PRK"}, headers=ADMIN
        ).json()["id"]

        def pages() -> str:
            return "".join(
                client.get(path).text
                for path in (
                    "/aegis/dashboard",
                    "/aegis",
                    "/aegis/projects",
                    f"/aegis/issues/{issue}",
                    "/admin/agents/runs",
                )
            )

        served = pages()
        assert all(link in served for link in links)
        assert f"/aegis/projects/{project}/sprints" in served
        assert f"/aegis/issues/{issue}/graph" in served
        monkeypatch.setattr(config, "UNPARK", "")
        quiet = pages()
        assert not any(link in quiet for link in links)
        assert "/sprints" not in quiet and "/timeline" not in quiet
        assert "/graph" not in quiet and "In flight" not in quiet


def test_a_parked_subsystems_old_failures_ask_for_nobody(tmp_path, monkeypatch):
    # WHY: a failure recorded before parking would keep the "needs you" badge
    # lit and link to a page that answers 410: nothing could ever clear it.
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        rule = client.post(
            "/automation/rules",
            json={
                "name": "triage",
                "trigger_verb": "created",
                "action_type": "comment",
                "action_params": {"body": "thanks"},
            },
            headers=ADMIN,
        ).json()
    conn = db.connect(db_file)
    try:
        conn.execute(
            "UPDATE automation_rules SET failure_count = 1, last_error = 'boom', "
            "last_error_at = datetime('now') WHERE id = ?",
            (rule["id"],),
        )
        conn.commit()
        admin = users.get_user(conn, 1)
        assert admin is not None

        def failing() -> tuple[int, int]:
            card = fleet_attention.build_attention(conn)
            count = next(
                signal["count"]
                for signal in card["signals"]
                if signal["key"] == "failing_automation_rules"
            )
            ranked = fleet_attention.build_attention_ranking(
                conn, signals={"failing_automation_rule"}, actor=admin
            )
            return count, len(ranked["items"])

        assert failing() == (1, 1)
        monkeypatch.setattr(config, "UNPARK", "")
        assert failing() == (0, 0)
    finally:
        conn.close()
