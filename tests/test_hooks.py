"""A seat keeps the protocol without remembering it (operator specification O2).

WHY: a seat is told to read its desk first and never to end a session holding
a claim. Both are prose, and prose is what a fresh session forgets. Claude
Code runs commands at fixed points of a session (hooks): `athena-mcp hook
session-start` puts the desk's gist into the session's context, and
`athena-mcp hook stop` keeps a turn from ending while a claim or an operator's
control is open. Each is held here by what the host would see: the text on
standard output, the JSON block, the exit code.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

from athena.mcp import config as mcp_config
from athena.mcp import hooks
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient


class _Stdin(io.StringIO):
    def isatty(self) -> bool:
        return False


def _hook(app, name, *, token, payload=None, extra=(), environ=None, home=None):
    """Run one hook as a host would: its exit code, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    env = {"ATHENA_TOKEN": token, "ATHENA_BASE_URL": "http://testserver"}
    code = hooks.run(
        [name, *extra],
        stdin=_Stdin(json.dumps(payload or {})),
        stdout=out,
        stderr=err,
        environ=env if environ is None else environ,
        home=home or Path("/nonexistent"),
        client_for=lambda base_url, key: AthenaClient(
            client=TestClient(app, headers=bearer(key))
        ),
    )
    return code, out.getvalue(), err.getvalue()


def _world(client):
    bootstrap(client)
    sol = onboard_agent(client)
    issue = client.post(
        "/issues",
        json={"title": "Fix the totals", "assignee_id": sol["user"]["id"]},
        headers=ADMIN,
    )
    assert issue.status_code == 201, issue.text
    return sol, issue.json()


def _claim(client, sol, issue):
    tag = client.get(f"/issues/{issue['id']}", headers=bearer(sol)).headers["ETag"]
    claimed = client.post(
        f"/issues/{issue['id']}/claim",
        json={},
        headers={**bearer(sol, run="sol-run"), "If-Match": tag},
    )
    assert claimed.status_code in (200, 201), claimed.text
    return claimed.json()


# ── O2.1: the desk's gist, into context ───────────────────────────────────────


def test_a_session_starts_with_its_desk_in_context(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        sol, issue = _world(client)
        token = sol["token"]["token"]

        code, text, err = _hook(app, "session-start", token=token)
        assert code == 0 and err == ""
        assert text.startswith("Athena (read at session start): you are Sol.")
        assert "claim_issue(" in text or "claim_next_ready(" in text
        assert "Call my_desk" in text
        assert len(text) <= hooks.CONTEXT_LIMIT

        _claim(client, sol, issue)
        code, text, _ = _hook(app, "session-start", token=token)
        assert f"You hold: issue #{issue['id']} (claim lapses " in text
        # Reading the desk wrote nothing: no run, no check-in, no cursor.
        trail = client.get(
            "/activity", params={"actor_id": sol["user"]["id"]}, headers=ADMIN
        ).json()
        assert [row["verb"] for row in trail].count("claimed") == 1


def test_the_gist_is_bounded_whatever_the_desk_holds():
    desk = {
        "identity": {"name": "Sol", "paused": True},
        "work": {
            "leases": {
                "items": [
                    {"issue_id": n, "expires_at": "2026-12-01T10:00:00Z"}
                    for n in range(1, 150)
                ]
            }
        },
        "next": [
            {"why": "x" * 300, "tool": "claim_issue", "arguments": {"issue_id": n}}
            for n in range(10)
        ],
    }
    text = hooks.session_start_text(desk)
    assert len(text) <= hooks.CONTEXT_LIMIT
    assert text.endswith("... (call my_desk)\n")
    assert "paused" in text


# ── O2.2: no end of a turn with a claim or a control open ─────────────────────


def test_a_turn_does_not_end_while_a_claim_is_held_and_is_told_once(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        sol, issue = _world(client)
        token = sol["token"]["token"]

        assert _hook(app, "stop", token=token) == (0, "", "")

        _claim(client, sol, issue)
        code, out, _ = _hook(app, "stop", token=token)
        assert code == 0
        block = json.loads(out)
        assert block["decision"] == "block"
        assert f"complete_claim(issue_id={issue['id']})" in block["reason"]
        assert f"yield_claim(issue_id={issue['id']})" in block["reason"]

        # Told once: continuing because of this hook, the stop is allowed.
        assert _hook(app, "stop", token=token, payload={"stop_hook_active": True}) == (
            0,
            "",
            "",
        )


def test_an_open_control_from_the_operator_holds_the_turn_too(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        sol, _ = _world(client)
        token = sol["token"]["token"]
        tagged = client.post(
            "/issues", json={"title": "tagged"}, headers=bearer(sol, run="goal-1")
        )
        assert tagged.status_code == 201, tagged.text
        control = client.post(
            "/run-controls",
            json={"run_id": "goal-1", "kind": "steer", "payload": "use approach B"},
            headers=ADMIN,
        ).json()

        reason = json.loads(_hook(app, "stop", token=token)[1])["reason"]
        assert f"control #{control['id']} is open: acknowledge_run_control" in reason

        acked = client.post(
            f"/run-controls/{control['id']}/acknowledge", headers=bearer(sol)
        )
        assert acked.status_code == 200, acked.text
        reason = json.loads(_hook(app, "stop", token=token)[1])["reason"]
        assert "complete_run_control or decline_run_control" in reason
        assert "acknowledge_run_control" not in reason


def test_a_hook_that_cannot_read_athena_never_traps_a_session():
    def down(base_url, key):
        raise ConnectionError("connection refused")

    for name in ("session-start", "stop"):
        out, err = io.StringIO(), io.StringIO()
        code = hooks.run(
            [name],
            stdin=_Stdin("{}"),
            stdout=out,
            stderr=err,
            environ={"ATHENA_TOKEN": "ath_x"},
            home=Path("/nonexistent"),
            client_for=down,
        )
        assert code == 0
        assert "Athena was not read (connection refused)" in err.getvalue()
        if name == "stop":
            assert out.getvalue() == ""
        else:
            assert "could not be read" in out.getvalue()


def test_no_hook_ever_exits_2_which_the_host_reads_as_a_block():
    out, err = io.StringIO(), io.StringIO()
    args = dict(stdin=_Stdin(""), stdout=out, stderr=err, environ={}, home=Path("/"))
    assert hooks.run([], **args) == 1
    assert hooks.run(["pre-tool"], **args) == 1
    assert hooks.run(["stop", "--colour"], **args) == 1
    # No token anywhere: the stop is allowed, and the person is told why.
    assert hooks.run(["stop"], **args) == 0
    assert "no ATHENA_TOKEN" in err.getvalue() and out.getvalue() == ""


# ── O2.3: the hooks find the token themselves ─────────────────────────────────


def _server(token, base="http://athena.local"):
    return {
        "mcpServers": {
            "athena": {
                "command": "athena-mcp",
                "env": {"ATHENA_BASE_URL": base, "ATHENA_TOKEN": token},
            }
        }
    }


def test_the_token_is_read_from_the_mcp_config_the_session_already_uses(tmp_path):
    project, home = tmp_path / "project", tmp_path / "home"
    project.mkdir()
    home.mkdir()
    env = {"CLAUDE_PROJECT_DIR": str(project)}
    with pytest.raises(hooks.NoConnection):
        hooks.connection(env, home=home)

    # ~/.claude.json: the user's servers, then the project's own before them.
    claude = {**_server("ath_user", "http://user")}
    (home / ".claude.json").write_text(json.dumps(claude))
    assert hooks.connection(env, home=home) == ("http://user", "ath_user")
    claude["projects"] = {str(project): _server("ath_local", "http://local")}
    (home / ".claude.json").write_text(json.dumps(claude))
    assert hooks.connection(env, home=home) == ("http://local", "ath_local")

    # The project's .mcp.json (where onboarding's printed config goes) first.
    (project / ".mcp.json").write_text(json.dumps(_server("ath_project")))
    assert hooks.connection(env, home=home) == ("http://athena.local", "ath_project")

    # The environment before any file, and an explicit file before everything.
    assert hooks.connection({**env, "ATHENA_TOKEN": "ath_env"}, home=home) == (
        hooks.DEFAULT_BASE_URL,
        "ath_env",
    )
    named = tmp_path / "other.json"
    named.write_text(
        json.dumps({"mcpServers": {"work": _server("ath_w")["mcpServers"]["athena"]}})
    )
    assert hooks.connection(
        {**env, "ATHENA_TOKEN": "ath_env"}, home=home, config=str(named), server="work"
    ) == ("http://athena.local", "ath_w")
    with pytest.raises(hooks.NoConnection):
        hooks.connection(env, home=home, config=str(named))


# ── O2.4: printed beside the MCP config ───────────────────────────────────────


def test_onboarding_prints_the_hooks_beside_the_mcp_config(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        settings = sol["claude_code_settings"]
        command = sol["mcp_config"]["mcpServers"]["athena"]["command"]
        start = settings["hooks"]["SessionStart"][0]
        stop = settings["hooks"]["Stop"][0]
        assert start["matcher"] == "startup|resume|clear|compact"
        assert start["hooks"][0]["command"].endswith(" hook session-start")
        assert stop["hooks"][0]["command"].endswith(" hook stop")
        assert command in stop["hooks"][0]["command"]
        assert "matcher" not in stop
        # No secret in the block: the hooks read the token from mcp_config.
        assert sol["token"]["token"] not in json.dumps(settings)

        minted = client.post(
            f"/users/{sol['user']['id']}/tokens",
            json={"scopes": ["read", "issue:write"]},
            headers=ADMIN,
        )
        assert minted.status_code == 201, minted.text
        assert minted.json()["claude_code_settings"] == settings


def test_a_path_with_a_space_stays_one_word_in_the_hook_command():
    printed = mcp_config.claude_code_hooks(command="/opt/my tools/athena-mcp")
    command = printed["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert command == "'/opt/my tools/athena-mcp' hook stop"


def test_the_entry_point_runs_a_hook_and_never_starts_a_server(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["athena-mcp", "hook", "stop"])
    monkeypatch.setattr(sys, "stdin", _Stdin('{"stop_hook_active": true}'))
    monkeypatch.setattr(
        mcp_server,
        "build_server",
        lambda *a, **k: pytest.fail("a hook must not build a server"),
    )
    with pytest.raises(SystemExit) as ended:
        mcp_server.main()
    assert ended.value.code == 0
    assert capsys.readouterr().out == ""


def test_a_pipe_nobody_closes_never_hangs_a_hook(monkeypatch):
    """WHY: run by hand from a shell whose standard input is an open pipe, the
    first build of the hooks waited forever for the host's JSON."""
    import os
    import time

    monkeypatch.setattr(hooks, "STDIN_SECONDS", 0.2)
    reader, writer = os.pipe()
    try:
        with os.fdopen(reader, "r") as stdin:
            started = time.monotonic()
            assert hooks._payload(stdin) == {}
            assert time.monotonic() - started < 2
    finally:
        os.close(writer)

    reader, writer = os.pipe()
    os.write(writer, b'{"stop_hook_active": true}')
    os.close(writer)
    with os.fdopen(reader, "r") as stdin:
        assert hooks._payload(stdin) == {"stop_hook_active": True}


def test_a_stream_select_refuses_is_read_as_the_host_closed_it(monkeypatch):
    import os

    def refuses(*args):
        raise OSError("select takes no pipes here")

    monkeypatch.setattr(hooks.select, "select", refuses)
    reader, writer = os.pipe()
    os.write(writer, b'{"stop_hook_active": false}')
    os.close(writer)
    with os.fdopen(reader, "r") as stdin:
        assert hooks._payload(stdin) == {"stop_hook_active": False}


def test_the_session_start_hook_never_reads_standard_input(tmp_path):
    class Untouchable(io.StringIO):
        def isatty(self) -> bool:
            return False

        def read(self, *args):
            raise AssertionError("session-start must not read stdin")

    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        sol, _ = _world(client)
        out, err = io.StringIO(), io.StringIO()
        code = hooks.run(
            ["session-start"],
            stdin=Untouchable(),
            stdout=out,
            stderr=err,
            environ={"ATHENA_TOKEN": sol["token"]["token"]},
            home=Path("/nonexistent"),
            client_for=lambda base_url, key: AthenaClient(
                client=TestClient(app, headers=bearer(key))
            ),
        )
        assert code == 0 and out.getvalue().startswith("Athena (read at")
