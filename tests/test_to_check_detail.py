"""The operator checks finished work in one read (M6).

WHY: in the measured run (docs/plans/archive/MEASURED_SPEC.md, F4) the operator
checked each finished issue with ``get_issue``, ``list_issue_comments`` and a
comment, about three calls an issue, where the folder an agent fleet could use
instead is one file. The To check row named the issue, who completed it and
when, and nothing of what was done. Each row now carries what a check reads:
the completion report as its completer wrote it and the commits a forge's CI
reported for the issue with what it said of each. A row too long for its
share of the lane says so and names ``get_issue_work_context``; checking
stays a comment.

The first build carried the issue's success criteria and no more of what it
asked. In the acceptance runs after it the operator still read each finished
issue with ``get_issue`` and ``list_issue_comments`` (24 to 46 of its 56 to
95 Athena calls a run): the criteria often said only "the rules above hold",
7 of 11 completions in one run were filed with no report, and what the agent
did say was in a comment. So a row carries the issue's body whole, the
completer's newest comment as ``note`` and ``more_comments``, how many other
comments its reader did not write, and a row that is not clipped is checked
from the desk alone.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from support import (
    ADMIN,
    add_user,
    as_user,
    bearer,
    bootstrap,
    login,
    make_app,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

from athena.aegis import forge, lease_commands, ready_queue
from athena.core import db, forge_events
from athena.mcp import results as mcp_results
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient

SHA_A = "a" * 40
SHA_B = "b" * 40

CRITERIA = "- the redirect keeps the query string\n- a test covers it"
BODY = (
    f"## Goal\nFix the redirect.\n\n## Success criteria\n{CRITERIA}\n\n## Notes\nnone\n"
)

RESULTS = [
    {"condition": "the redirect keeps the query string", "state": "met", "note": ""},
    {
        "condition": "a test covers it",
        "state": "met",
        "note": "tests/test_redirect.py",
        "subject": ["redirect"],
    },
]
EVIDENCE = [
    {
        "kind": "command",
        "command": "pytest -q tests/test_redirect.py",
        "outcome": "3 passed",
        "scope": "actual-run",
    },
    "Checked by hand in a browser.",
]


def _ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def _workspace(client) -> dict:
    """Ann the operator, Sol a seat, project ATH and an issue Ann files for Sol."""
    bootstrap(client)
    sol = onboard_agent(client)
    project = _ok(
        client.post("/projects", json={"key": "ATH", "name": "Athena"}, headers=ADMIN),
        201,
    )
    return {"sol": sol, "project": project}


def _filed(client, made, *, body=BODY, title="Fix the redirect") -> dict:
    return _ok(
        client.post(
            "/issues",
            json={
                "title": title,
                "body": body,
                "project_id": made["project"]["id"],
                "assignee_id": made["sol"]["user"]["id"],
            },
            headers=ADMIN,
        ),
        201,
    )


def _completed(client, made, issue, **report) -> dict:
    seat = bearer(made["sol"])
    read = client.get(f"/issues/{issue['id']}", headers=seat)
    held = _ok(
        client.post(
            f"/issues/{issue['id']}/claim",
            json={},
            headers={**seat, "If-Match": read.headers["etag"]},
        ),
        201,
    )
    return _ok(
        client.post(
            f"/issues/{issue['id']}/complete",
            json={"generation": held["generation"], **report},
            headers=seat,
        )
    )


def _ci(db_file, issue_id, *checks: tuple[str, str, str, str]) -> None:
    """What a forge source said, as the landing rule keeps it: (check, commit,
    state, said_at) per row, in the order they were first reported."""
    conn = db.connect(db_file)
    try:
        for name, sha, state, said_at in checks:
            forge.record_check(
                conn,
                issue_id=issue_id,
                source_name="gh",
                check=forge_events.CheckResult(
                    name=name,
                    sha=sha,
                    branch="ATH-1-fix",
                    state=state,
                    url=None,
                    said_at=said_at,
                ),
                reported_at=said_at.replace("T", " ").rstrip("Z"),
            )
        conn.commit()
    finally:
        conn.close()


def _row(desk_answer: dict) -> dict:
    (row,) = desk_answer["work"]["to_check"]["items"]
    return row


def test_a_to_check_row_carries_what_the_check_reads(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        issue = _filed(client, made)
        _completed(
            client,
            made,
            issue,
            results=RESULTS,
            evidence=EVIDENCE,
            verdict="PASS",
            unfinished=["the docs page"],
            usage={"input_tokens": 1200},
        )
        _ci(
            db_file,
            issue["id"],
            ("test", SHA_A, "failure", "2026-12-01T10:00:00Z"),
            ("test", SHA_B, "success", "2026-12-01T11:00:00Z"),
            ("lint", SHA_B, "pending", "2026-12-01T11:01:00Z"),
        )

        answer = _ok(client.get("/desk", headers=ADMIN))
        row = _row(answer)
        sol = {"id": made["sol"]["user"]["id"], "is_agent": True}

        # The report as its completer wrote it: results with their states,
        # evidence, the verdict and what is unfinished. Each object holding
        # the completer's words says whose they are. What the run spent is
        # not part of a check.
        report = row["report"]
        assert report["authored_by"] == sol
        assert report["verdict"] == "PASS"
        assert report["unfinished"] == ["the docs page"]
        assert "usage" not in report
        assert [
            {k: v for k, v in item.items() if k != "authored_by"}
            for item in report["results"]
        ] == RESULTS
        assert all(item["authored_by"] == sol for item in report["results"])
        assert [
            {k: v for k, v in item.items() if k != "authored_by"}
            for item in report["evidence"]
        ] == [EVIDENCE[0], {"kind": "note", "note": EVIDENCE[1]}]

        # What the issue asked, whole, under the issue whose text it is. The
        # success criteria are part of it, so they are not said twice.
        assert row["issue"]["body"] == BODY.strip()
        assert "success_criteria" not in row["issue"]
        assert row["issue"]["authored_by"] == {"id": 1, "is_agent": False}
        # Nobody commented, and the row says so: there is no thread to read.
        assert row["more_comments"] == 0 and "note" not in row

        # Every commit CI reported for it, newest first, with the checks
        # combined and counted by state; the newest is the row's `ci`.
        commits = row["ci_commits"]
        assert commits["total"] == 2 and commits["clipped"] is False
        newest, older = commits["items"]
        assert (newest["commit"], newest["state"], newest["checks"]) == (
            SHA_B,
            "pending",
            {"pending": 1, "success": 1},
        )
        assert (older["commit"], older["state"], older["checks"]) == (
            SHA_A,
            "failure",
            {"failure": 1},
        )
        assert newest["said_by"] == older["said_by"] == "gh"
        assert row["ci"] == {"state": "pending", "commit": SHA_B, "said_by": "gh"}

        # Whole, so nothing names another read: the move is the check itself,
        # a comment (or the close the words name).
        assert "clipped" not in row and "next" not in row
        move = answer["next"][0]
        assert (move["tool"], move["arguments"]) == (
            "comment_on_issue",
            {"issue_id": issue["id"]},
        )
        assert "left it open for you" in move["why"]
        assert (
            "what it asked and what was said of it are in work.to_check"
            in (move["why"])
        )

        # The lean desk the operator's my_desk answers carries the same.
        lean = _ok(client.get("/desk", params={"lean": "true"}, headers=ADMIN))
        assert _row(lean)["report"]["results"] == report["results"]
        assert _row(lean)["issue"]["body"] == BODY.strip()

        # One comment checks it, and takes it off.
        _ok(
            client.post(
                f"/issues/{issue['id']}/comments",
                json={"body": "Checked."},
                headers=ADMIN,
            ),
            201,
        )
        assert (
            _ok(client.get("/desk", headers=ADMIN))["work"]["to_check"]["items"] == []
        )


def _said(client, token_or_headers, issue, body) -> dict:
    return _ok(
        client.post(
            f"/issues/{issue['id']}/comments",
            json={"body": body},
            headers=token_or_headers,
        ),
        201,
    )


def test_a_row_without_a_report_carries_what_was_asked_and_said(tmp_path):
    """The usual completion in the measured runs: no report, a comment saying
    what was done, and criteria that point back at the body. The row is the
    whole check, so its move is the comment."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        seat = bearer(made["sol"])
        body = (
            "Deleting takes an id.\n\nRules:\n- an unknown id exits 1\n\n"
            "## Success criteria\nThe rules above hold."
        )
        issue = _filed(client, made, body=body)
        _said(client, seat, issue, "First pass pushed.")
        _said(client, ADMIN, issue, "Keep the exit code.")
        _said(client, seat, issue, "  Done in 3f2a9c1: unknown ids exit 1.\n")
        _completed(client, made, issue)

        answer = _ok(client.get("/desk", headers=ADMIN))
        row = _row(answer)
        for absent in ("report", "ci_commits", "clipped", "next"):
            assert absent not in row, absent
        assert row["issue"]["body"] == body
        assert "success_criteria" not in row["issue"]
        # The completer's newest comment, with whose words it is. Beside it
        # the row counts what else was said that its reader did not write:
        # Sol's earlier comment, and not the checker's own. Counting every
        # comment, the measured operator opened each thread whose one comment
        # was its own answer.
        sol = {"id": made["sol"]["user"]["id"], "is_agent": True}
        note = row["note"]
        assert note["text"] == "Done in 3f2a9c1: unknown ids exit 1."
        assert note["authored_by"] == sol
        assert isinstance(note["comment_id"], int) and note["at"]
        assert row["more_comments"] == 1
        move = answer["next"][0]
        assert (move["tool"], move["arguments"]) == (
            "comment_on_issue",
            {"issue_id": issue["id"]},
        )

        # A comment its completer writes after completing is the newest, and
        # does not answer the completion: the row stays.
        _said(client, seat, issue, "Also covered the empty file.")
        row = _row(_ok(client.get("/desk", headers=ADMIN)))
        assert row["note"]["text"] == "Also covered the empty file."
        assert row["more_comments"] == 2


def test_a_bare_row_says_there_is_nothing_more_to_read(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        issue = _filed(client, made, body="Just fix it.")
        _completed(client, made, issue)
        answer = _ok(client.get("/desk", headers=ADMIN))
        row = _row(answer)
        for absent in ("report", "note", "ci_commits", "clipped", "next"):
            assert absent not in row, absent
        assert row["issue"]["body"] == "Just fix it."
        assert row["more_comments"] == 0
        # The checker's own comment before the completion is not counted
        # either way: nothing was said to it.
        assert answer["next"][0]["tool"] == "comment_on_issue"


def _detail_size(row: dict) -> int:
    return len(ready_queue.check_detail_text(row))


def test_a_row_longer_than_its_share_is_clipped_and_says_where_the_rest_is(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        long_criteria = "\n".join(f"- criterion {n}: " + "x" * 80 for n in range(120))
        first = _filed(
            client, made, body=f"## Success criteria\n{long_criteria}\n", title="Long"
        )
        many = [
            {
                "condition": f"condition {n} " + "c" * 150,
                "state": "met",
                "note": "n" * 180,
            }
            for n in range(lease_commands.MAX_COMPLETION_RESULTS)
        ]
        _completed(client, made, first, results=many, verdict="PASS-WITH-NOTES")

        answer = _ok(client.get("/desk", headers=ADMIN))
        row = _row(answer)
        assert row["clipped"] is True
        assert row["next"] == {
            "tool": "get_issue_work_context",
            "arguments": {"issue_id": first["id"]},
        }
        # Within its share of the lane: the whole lane, for a lane of one.
        assert _detail_size(row) <= ready_queue.TO_CHECK_DETAIL_CHARS
        # A body that must be cut gives way to its success criteria, and
        # what is kept is the start of what was written; a cut text says so.
        assert "body" not in row["issue"]
        criteria = row["issue"]["success_criteria"]
        assert long_criteria.startswith(criteria.removesuffix("…"))
        assert criteria.endswith("…")
        kept = row["report"]["results"]
        assert kept and len(kept) <= len(many)
        assert kept[0]["condition"].startswith("condition 0 ")
        assert row["report"]["verdict"] == "PASS-WITH-NOTES"
        # A clipped row's move reads the issue whole.
        move = answer["next"][0]
        assert (move["tool"], move["arguments"]) == (
            "get_issue_work_context",
            {"issue_id": first["id"]},
        )

        # A second row takes what it needs of the lane, which is less than
        # half; the long row keeps the rest (P1), so the two together still
        # fit the lane.
        second = _filed(client, made, title="Second")
        _completed(client, made, second, results=RESULTS, evidence=EVIDENCE)
        rows = _ok(client.get("/desk", headers=ADMIN))["work"]["to_check"]["items"]
        assert [r["issue"]["id"] for r in rows] == [first["id"], second["id"]]
        assert "clipped" not in rows[1]
        assert _detail_size(rows[1]) < ready_queue.TO_CHECK_DETAIL_CHARS // 2
        assert rows[0]["clipped"] is True
        assert _detail_size(rows[0]) > ready_queue.TO_CHECK_DETAIL_CHARS // 2
        assert (
            _detail_size(rows[0]) + _detail_size(rows[1])
            <= ready_queue.TO_CHECK_DETAIL_CHARS
        )


def test_a_long_body_with_no_criteria_and_a_long_note_are_cut(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        lines = "\n".join(f"line {n}: " + "b" * 90 for n in range(200))
        issue = _filed(client, made, body=lines)
        said = "s" * 9_000
        _said(client, bearer(made["sol"]), issue, said)
        _completed(client, made, issue)
        row = _row(_ok(client.get("/desk", headers=ADMIN)))
        assert row["clipped"] is True
        assert row["next"]["tool"] == "get_issue_work_context"
        assert _detail_size(row) <= ready_queue.TO_CHECK_DETAIL_CHARS
        # No criteria to fall back on: the body's own start, cut at a line.
        body = row["issue"]["body"]
        assert body.endswith("…") and lines.startswith(body.removesuffix("…"))
        assert body.removesuffix("…").splitlines()[-1].startswith("line ")
        text = row["note"]["text"]
        assert text.endswith("…") and said.startswith(text.removesuffix("…"))
        # The note still says whose words it is, and which comment to open.
        assert row["note"]["authored_by"]["id"] == made["sol"]["user"]["id"]
        assert row["note"]["comment_id"]


def test_what_the_reader_may_not_see_stays_out(tmp_path):
    """Hidden reads as missing: a checker who can no longer see the project
    has no row, and nothing the row would carry reaches its desk."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        mo = add_user(client, "mo@e.com", name="Mo")
        issue = _ok(
            client.post(
                "/issues",
                json={
                    "title": "Quiet work",
                    "body": "## Success criteria\nZEBRA-CRITERIA\n",
                    "project_id": made["project"]["id"],
                    "assignee_id": mo["id"],
                },
                headers=ADMIN,
            ),
            201,
        )
        _ok(
            client.post(
                f"/issues/{issue['id']}/contributors",
                json={"user_id": made["sol"]["user"]["id"]},
                headers=ADMIN,
            ),
            201,
        )
        _said(client, bearer(made["sol"]), issue, "ZEBRA-NOTE")
        _completed(
            client,
            made,
            issue,
            results=[{"condition": "ZEBRA-RESULT", "state": "met", "note": ""}],
        )
        _ci(db_file, issue["id"], ("test", SHA_A, "success", "2026-12-01T10:00:00Z"))
        mine = _ok(client.get("/desk", headers=as_user(mo["id"])))
        assert _row(mine)["report"]["results"][0]["condition"] == "ZEBRA-RESULT"
        assert _row(mine)["note"]["text"] == "ZEBRA-NOTE"

        _ok(
            client.put(
                f"/projects/{made['project']['id']}/visibility",
                json={"visibility": "private"},
                headers=ADMIN,
            )
        )
        hidden = _ok(client.get("/desk", headers=as_user(mo["id"])))
        assert hidden["work"]["to_check"]["items"] == []
        text = json.dumps(hidden)
        for secret in ("ZEBRA-RESULT", "ZEBRA-CRITERIA", "ZEBRA-NOTE", SHA_A):
            assert secret not in text, secret
        # The operator, who sees the project, still has it.
        assert _row(_ok(client.get("/desk", headers=ADMIN)))["report"]


def test_the_dashboards_to_check_panel_shows_the_report_and_the_commits(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        issue = _filed(client, made)
        _completed(client, made, issue, results=RESULTS, verdict="PASS")
        _ci(
            db_file,
            issue["id"],
            ("test", SHA_A, "failure", "2026-12-01T10:00:00Z"),
            ("test", SHA_B, "success", "2026-12-01T11:00:00Z"),
        )
        login(client, "a@e.com")
        page = client.get("/aegis/dashboard")
        assert page.status_code == 200, page.text
        panel = page.text.split('id="to-check"', 1)[1].split("</section>", 1)[0]
        assert "Reported completion (advisory)" in panel
        assert "the redirect keeps the query string" in panel
        assert f'title="{SHA_A}"' in panel and f'title="{SHA_B}"' in panel


def test_the_commits_are_newest_first_and_bounded(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        issue = _filed(client, made)
    shas = [f"{n:x}" * 40 for n in range(1, 9)]
    _ci(
        db_file,
        issue["id"],
        *[
            ("test", sha, "success", f"2026-12-01T10:0{n}:00Z")
            for n, sha in enumerate(shas)
        ],
    )
    conn = db.connect(db_file)
    try:
        found = forge.commits_ci(conn, [issue["id"], 999])
    finally:
        conn.close()
    block = found[issue["id"]]
    assert set(found) == {issue["id"]}
    assert [item["commit"] for item in block["items"]] == shas[::-1][
        : forge.COMMITS_LIMIT
    ]
    assert block["total"] == len(shas) and block["clipped"] is True


def _my_desk_over_mcp(app, onboarded) -> tuple[dict, int]:
    """``my_desk`` as the agent's printed config answers it, and its size."""
    env = dict(onboarded["mcp_config"]["mcpServers"]["athena"]["env"])
    api = AthenaClient(
        client=TestClient(app, headers=bearer(env["ATHENA_TOKEN"])), run_id="cora-run"
    )
    server = mcp_server.build_server(
        api,
        scopes=mcp_server.probe_scopes(api),
        profile=mcp_server.profile_from_env(env),
    )

    async def play():
        async with mcp_sessions(server) as (session,):
            result = await session.call_tool("my_desk", {})
            (block,) = result.content
            return block.text

    text = run_agents(play())
    return json.loads(text), len(text)


def test_five_full_rows_fit_the_desks_budget_by_the_lanes_own_cut(tmp_path):
    """The lane at its limit, every report as long as the claim command takes:
    each row is cut to its share and says so, and the desk an agent reads is
    within its budget without the structural cut reaching the lane."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        cora = onboard_agent(client, email="cora@e.com", name="Cora")
        longest = [
            {"condition": f"{n}: " + "c" * 150, "state": "met", "note": "n" * 150}
            for n in range(lease_commands.MAX_COMPLETION_RESULTS)
        ]
        filed = []
        for n in range(ready_queue.TO_CHECK_LIMIT):
            issue = _ok(
                client.post(
                    "/issues",
                    json={
                        "title": f"Piece {n}",
                        "body": "## Success criteria\n" + "- it holds\n" * 300,
                        "project_id": made["project"]["id"],
                        "assignee_id": made["sol"]["user"]["id"],
                    },
                    headers=bearer(cora),
                ),
                201,
            )
            _completed(client, made, issue, results=longest, verdict="PASS")
            filed.append(issue["id"])

        # The notices of the five completions are another lane, with its own
        # cut (a notification group carries its newest event whole, report
        # and all): read, they leave the desk to this lane and its neighbours.
        _ok(client.post("/notifications/read_all", headers=bearer(cora)))
        answer, size = _my_desk_over_mcp(app, cora)
        assert size <= mcp_server.DEFAULT_RESPONSE_BUDGET
        rows = answer["work"]["to_check"]["items"]
        assert [row["issue"]["id"] for row in rows] == filed
        share = ready_queue.TO_CHECK_DETAIL_CHARS // len(rows)
        for row in rows:
            assert row["clipped"] is True
            assert row["next"]["tool"] == "get_issue_work_context"
            assert row["report"]["results"], row
            assert len(ready_queue.check_detail_text(row)) <= share
        cuts = answer.get(mcp_results.TRUNCATED_KEY, {})
        assert not [path for path in cuts if "to_check" in path], cuts
