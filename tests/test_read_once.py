"""Read once a session (M5 of docs/plans/archive/MEASURED_SPEC.md, its first half).

WHY: a project's conventions page travels inline with every work context of
the project's issues (habit E8.1), and a seat read the work context 1.73 times
per landed issue: 6.6 KB a read, about a quarter of it that page, repeated on
every read. Within one ``athena-mcp`` process (one agent session), a project
page the process already sent whole now comes back as a stub,
``{kind, id, title, authored_by, unchanged: true, next}``, whose ``next`` is the
same ``get_issue_work_context`` with ``repeat=true`` and whose hint says the
page was sent earlier in this session: legible to an agent that never saw it
(compaction, a lost context). A page whose content changed since comes back
whole, and so does every page in a new process: the memory is the process's,
never the server's (D92). ``explain=true`` answers what REST answers, whole.
A page is remembered only as the answer carried it, after its budget, so a page
the packet or the budget clipped is never stubbed.
"""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
import pytest
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

from athena.mcp import results
from athena.mcp import server as mcp_server
from athena.mcp.client import AthenaClient
from athena.mcp.tools_read import PAGE_SENT_HINT

# About the size of the measured run's conventions page: a quarter of a read.
CONVENTIONS = "".join(
    f"- Rule {n}: run `pytest -q` and `ruff check` before you complete; "
    "write the commit as the issue key and a sentence.\n"
    for n in range(14)
)


@pytest.fixture
def team(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        project = client.post(
            "/projects", json={"name": "Tally", "key": "TALLY"}, headers=ADMIN
        ).json()
        space = client.post(
            "/spaces", json={"key": "ENG", "name": "Eng"}, headers=ADMIN
        ).json()

        def page(title: str, body: str) -> dict:
            made = client.post(
                f"/spaces/{space['id']}/pages",
                json={"title": title, "body": body},
                headers=ADMIN,
            )
            assert made.status_code == 201, made.text
            return made.json()

        conventions = page("How we work", CONVENTIONS)
        style = page("Style", "Four spaces.")
        described = client.patch(
            f"/projects/{project['id']}",
            json={
                "description": (
                    f"Read [[page:{conventions['id']}]] before you start. "
                    f"Style: [[page:{style['id']}]]."
                )
            },
            headers=ADMIN,
        )
        assert described.status_code == 200, described.text

        def issue(title: str) -> dict:
            made = client.post(
                "/issues",
                json={
                    "title": title,
                    "body": "Count the lockouts.",
                    "project_id": project["id"],
                    "assignee_id": sol["user"]["id"],
                },
                headers=ADMIN,
            )
            assert made.status_code == 201, made.text
            return made.json()

        def session():
            """A new athena-mcp process for Sol: its own memory."""
            return mcp_server.build_server(
                AthenaClient(client=TestClient(app, headers=bearer(sol))),
                profile=mcp_server.PROFILES["seat"],
            )

        yield {
            "client": client,
            "issue": issue,
            "session": session,
            "conventions": conventions,
            "style": style,
        }


def _read(server, **arguments) -> tuple[dict, int]:
    """One work-context read: the answer and the characters sent (F12)."""
    content, structured = asyncio.run(
        server.call_tool("get_issue_work_context", arguments)
    )
    answer = json.loads(content[0].text)
    assert answer == structured
    return answer, results.serialized_size(answer)


def _pages(answer: dict) -> dict[str, dict]:
    return {page["title"]: page for page in answer["project"]["pages"]["items"]}


def test_a_page_sent_whole_comes_back_as_a_stub_that_names_its_call(team):
    first_issue, second_issue = team["issue"]("Lockouts"), team["issue"]("Totals")
    seat = team["session"]()
    first, first_bytes = _read(seat, issue_id=first_issue["id"])
    assert _pages(first)["How we work"]["body"]["text"] == CONVENTIONS

    again, again_bytes = _read(seat, issue_id=first_issue["id"])
    other, other_bytes = _read(seat, issue_id=second_issue["id"])
    stub = _pages(again)["How we work"]
    assert stub == {
        "kind": "page",
        "id": team["conventions"]["id"],
        "title": "How we work",
        "authored_by": {"id": 1, "is_agent": False},
        "unchanged": True,
        "next": {
            "tool": "get_issue_work_context",
            "arguments": {"issue_id": first_issue["id"], "repeat": True},
            "hint": PAGE_SENT_HINT,
        },
    }
    # Every issue of the project: the page went once this session. A page of
    # a line is cheaper sent again than named, and is.
    assert _pages(other)["How we work"]["unchanged"] is True
    assert _pages(other)["Style"] == _pages(first)["Style"]
    # The rest of the packet is as it was.
    assert {k: v for k, v in again.items() if k != "project"} == {
        k: v for k, v in first.items() if k != "project"
    }
    print(
        f"M5 work context: first read {first_bytes} bytes, "
        f"second {again_bytes}, another issue of the project {other_bytes}"
    )
    assert first_bytes - again_bytes == results.serialized_size(
        _pages(first)["How we work"]
    ) - results.serialized_size(stub)

    # The call the stub names sends it whole, as the first read did.
    whole, _ = _read(seat, **stub["next"]["arguments"])
    assert whole == first


def test_a_changed_page_comes_back_whole(team):
    item = team["issue"]("Lockouts")
    seat = team["session"]()
    _read(seat, issue_id=item["id"])
    page = team["conventions"]
    tag = team["client"].get(f"/pages/{page['id']}", headers=ADMIN).headers["ETag"]
    edited = team["client"].patch(
        f"/pages/{page['id']}",
        json={"body": CONVENTIONS + "- Rule 14: and say what you did not do.\n"},
        headers={**ADMIN, "If-Match": tag},
    )
    assert edited.status_code == 200, edited.text
    after, _ = _read(seat, issue_id=item["id"])
    assert _pages(after)["How we work"]["body"]["text"].endswith("did not do.\n")
    # Sent whole again, it is remembered as it is now.
    assert _pages(_read(seat, issue_id=item["id"])[0])["How we work"]["unchanged"]


def test_the_memory_is_the_processes_and_explain_answers_whole(team):
    item = team["issue"]("Lockouts")
    seat = team["session"]()
    _read(seat, issue_id=item["id"])
    # A new process (a restart, another session) has seen nothing.
    fresh, _ = _read(team["session"](), issue_id=item["id"])
    assert "unchanged" not in _pages(fresh)["How we work"]
    # explain=true answers what REST answers.
    explained, _ = _read(seat, issue_id=item["id"], explain=True)
    assert _pages(explained)["How we work"]["body"]["text"] == CONVENTIONS
    # The brief packet carries the project so a session is sent its rules
    # once (D95, tests/test_claim_carries_project_rules.py): all of it went
    # above, so here it is one stub.
    brief, _ = _read(seat, issue_id=item["id"], brief=True)
    assert brief["project"]["unchanged"] is True
    assert "description" not in brief["project"]


def test_a_page_the_packet_clipped_is_never_a_stub(team):
    long_page = team["conventions"]
    tag = team["client"].get(f"/pages/{long_page['id']}", headers=ADMIN).headers["ETag"]
    grown = team["client"].patch(
        f"/pages/{long_page['id']}",
        json={"body": CONVENTIONS * 80},
        headers={**ADMIN, "If-Match": tag},
    )
    assert grown.status_code == 200, grown.text
    item = team["issue"]("Lockouts")
    seat = team["session"]()
    for _ in range(2):
        answer, _sent = _read(seat, issue_id=item["id"])
        page = _pages(answer)["How we work"]
        assert page["body"]["truncated"] is True and "unchanged" not in page


def test_a_page_the_budget_cut_is_not_remembered():
    """What is remembered is the answer as sent: a page whose text the budget
    capped was not sent whole, and is sent again."""
    from athena.mcp.tools_read import read_once

    page = {
        "kind": "page",
        "id": 4,
        "title": "How we work",
        "body": {"text": "x" * 50, "total_chars": 50, "truncated": False},
    }
    packet = {"issue": {"id": 9}, "project": {"pages": {"items": [page]}}}
    sent: dict[int, str] = {}
    with results.budget(None):
        read_once(json.loads(json.dumps(packet)), sent, again=False)
        capped = json.loads(json.dumps(packet))
        capped["project"]["pages"]["items"][0]["body"]["text"] = "x" * 10
        results.sent(capped)
    assert sent == {}
    with results.budget(None):
        read_once(json.loads(json.dumps(packet)), sent, again=False)
        results.sent(packet)
    assert list(sent) == [4]
    with pytest.raises(RuntimeError, match="tool call in progress"):
        results.when_sent(lambda answer: None)
