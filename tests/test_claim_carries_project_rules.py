"""A claim answers with its project's rules, once a session (D95).

WHY: once a claim answered with the issue's brief work context (M2), seats
stopped reading the full one: sessions that read it fell from 4 to 7 a
measured run to 1 or 2. The full packet was the only place the project's
conventions page reached a seat, and the brief packet carries no project. The
conventions said to commit under the seat's own name; commits under the
harness's default name rose from none to 2, 3 and 9 a run. Fewer calls, and
work done by rules nobody was shown.

So the brief packet ``athena-mcp`` reads (for a claim's ``work`` and for
``get_issue_work_context(brief=true)``) carries the full packet's ``project``,
second as it is there. The process remembers what it sent (M5's read-once
memory, shared by the read and the claims): the first claim of a session
carries the description and pages whole, and later ones a stub of one line
naming the call that sends them again. REST's ``brief=true`` is what it was;
``rules=true`` beside it is the new read.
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
from athena.mcp.tools_read import PAGE_SENT_HINT, RULES_SENT_HINT

CONVENTIONS = "".join(
    f"- Rule {n}: commit as yourself (`git -c user.name=<you>`), run `pytest "
    "-q` before you complete.\n"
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

        def describe(text: str) -> None:
            described = client.patch(
                f"/projects/{project['id']}",
                json={"description": text},
                headers=ADMIN,
            )
            assert described.status_code == 200, described.text

        conventions = page("How we work", CONVENTIONS)
        describe(f"A tracker. How we work: [[page:{conventions['id']}]].")

        def issue(title: str, body: str = "Count the lockouts.") -> dict:
            made = client.post(
                "/issues",
                json={
                    "title": title,
                    "body": body,
                    "priority": "high",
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
            "sol": bearer(sol),
            "issue": issue,
            "page": page,
            "describe": describe,
            "session": session,
            "project": project,
            "conventions": conventions,
        }


def _call(server, name: str, arguments: dict) -> tuple[dict, int]:
    content, structured = asyncio.run(server.call_tool(name, arguments))
    answer = json.loads(content[0].text)
    assert answer == structured
    return answer, results.serialized_size(answer)


def _done(server, claimed: dict) -> None:
    _call(
        server,
        "complete_claim",
        {
            "issue_id": claimed["issue"]["id"],
            "generation": claimed["lease"]["generation"],
        },
    )


def test_the_first_claim_of_a_session_carries_the_rules_and_later_ones_a_stub(team):
    first_issue, second_issue = team["issue"]("Lockouts"), team["issue"]("Totals")
    seat = team["session"]()
    first, first_bytes = _call(seat, "claim_next_ready", {})
    assert first["claimed"] is True and first["issue"]["id"] == first_issue["id"]
    work = first["work"]
    # Second in the packet, after the issue and its tag, as the full one has it.
    assert list(work)[:6] == [
        "schema",
        "scope",
        "brief",
        "issue",
        "issue_etag",
        "project",
    ]
    project = work["project"]
    assert project["description"]["text"].startswith("A tracker. How we work:")
    (page,) = project["pages"]["items"]
    assert page["title"] == "How we work" and page["body"]["text"] == CONVENTIONS
    assert page["authored_by"] == {"id": 1, "is_agent": False}
    _done(seat, first)

    second, second_bytes = _call(seat, "claim_next_ready", {})
    assert second["issue"]["id"] == second_issue["id"]
    assert second["work"]["project"] == {
        "id": team["project"]["id"],
        "key": "TALLY",
        "name": "Tally",
        "authored_by": {"id": 1, "is_agent": False},
        "unchanged": True,
        "next": {
            "tool": "get_issue_work_context",
            "arguments": {
                "issue_id": second_issue["id"],
                "brief": True,
                "repeat": True,
            },
            "hint": RULES_SENT_HINT,
        },
    }
    print(
        f"D95 claim: the session's first {first_bytes} bytes (rules "
        f"{results.serialized_size(project)}), a later one {second_bytes}"
    )
    assert second_bytes < first_bytes - len(CONVENTIONS)

    # The call the stub names sends the rules whole, in the brief packet.
    again, _ = _call(seat, **_as_call(second["work"]["project"]["next"]))
    assert again["brief"] is True
    assert again["project"]["pages"]["items"][0]["body"]["text"] == CONVENTIONS
    # And the brief read is the claim's object: a stub again.
    brief, _ = _call(
        seat, "get_issue_work_context", {"issue_id": second_issue["id"], "brief": True}
    )
    assert brief == second["work"]


def _as_call(next_call: dict) -> dict:
    return {"name": next_call["tool"], "arguments": next_call["arguments"]}


def test_a_new_session_is_sent_the_rules_again(team):
    team["issue"]("Lockouts")
    team["issue"]("Totals")
    seat = team["session"]()
    _done(seat, _call(seat, "claim_next_ready", {})[0])
    fresh, _ = _call(team["session"](), "claim_next_ready", {})
    assert fresh["work"]["project"]["pages"]["items"][0]["body"]["text"] == CONVENTIONS


def test_the_read_and_the_claims_share_one_memory(team):
    """The full read sends the page; a claim after it has nothing new to
    send. A claim sends it; the full read after it names the page as sent."""
    first_issue = team["issue"]("Lockouts")
    seat = team["session"]()
    _call(seat, "get_issue_work_context", {"issue_id": first_issue["id"]})
    claimed, _ = _call(seat, "claim_next_ready", {})
    assert claimed["work"]["project"]["unchanged"] is True

    other = team["session"]()
    second_issue = team["issue"]("Totals")
    _done(seat, claimed)
    taken, _ = _call(other, "claim_next_ready", {})
    assert taken["issue"]["id"] == second_issue["id"]
    assert "unchanged" not in taken["work"]["project"]
    full, _ = _call(other, "get_issue_work_context", {"issue_id": second_issue["id"]})
    (page,) = full["project"]["pages"]["items"]
    assert page["unchanged"] is True and page["next"]["hint"] == PAGE_SENT_HINT
    # The full packet keeps its description: only a brief packet's block is
    # one stub.
    assert full["project"]["description"]["text"].startswith("A tracker.")


def test_what_changed_since_is_sent_again(team):
    for title in ("One", "Two", "Three"):
        team["issue"](title)
    seat = team["session"]()
    _done(seat, _call(seat, "claim_next_ready", {})[0])

    # A changed page: sent whole, with the description it hangs from.
    page = team["conventions"]
    tag = team["client"].get(f"/pages/{page['id']}", headers=ADMIN).headers["ETag"]
    edited = team["client"].patch(
        f"/pages/{page['id']}",
        json={"body": CONVENTIONS + "- Rule 14: say what you did not do.\n"},
        headers={**ADMIN, "If-Match": tag},
    )
    assert edited.status_code == 200, edited.text
    second, _ = _call(seat, "claim_next_ready", {})
    project = second["work"]["project"]
    assert project["pages"]["items"][0]["body"]["text"].endswith("did not do.\n")
    assert "unchanged" not in project
    _done(seat, second)

    # A changed description: the block again, its unchanged page as a stub.
    team["describe"](f"A tracker, v2. How we work: [[page:{page['id']}]].")
    third, _ = _call(seat, "claim_next_ready", {})
    project = third["work"]["project"]
    assert project["description"]["text"].startswith("A tracker, v2.")
    assert project["pages"]["items"][0]["unchanged"] is True


def test_rules_too_long_for_a_claim_are_cut_and_read_whole_by_the_brief_read(team):
    long_one = team["page"]("Architecture", "a" * 7_500)
    long_two = team["page"]("Runbook", "r" * 7_500)
    team["describe"](
        f"How we work: [[page:{team['conventions']['id']}]], "
        f"[[page:{long_one['id']}]], [[page:{long_two['id']}]]."
    )
    item = team["issue"]("Lockouts")
    seat = team["session"]()
    claimed, sent = _call(seat, "claim_next_ready", {})
    assert sent <= mcp_server.response_budget("claim_next_ready")
    # The claim itself, and the task, are whole; the pages gave way first.
    assert claimed["lease"]["generation"]
    assert claimed["work"]["issue"]["description"]["truncated"] is False
    pages = {p["title"]: p for p in claimed["work"]["project"]["pages"]["items"]}
    assert pages["Architecture"]["body"]["truncated"] is True
    assert pages["How we work"]["body"]["truncated"] is False
    mark = claimed[results.TRUNCATED_KEY]["work.project.pages.items[*].body.text"]
    assert mark["next"] == {
        "tool": "get_issue_work_context",
        "arguments": {"issue_id": item["id"], "brief": True},
    }
    # That read, with twice the budget, sends the cut pages whole; the page
    # the claim did send whole is a stub there.
    whole, _ = _call(seat, **_as_call(mark["next"]))
    pages = {p["title"]: p for p in whole["project"]["pages"]["items"]}
    assert pages["Architecture"]["body"]["text"] == "a" * 7_500
    assert pages["Runbook"]["body"]["text"] == "r" * 7_500
    assert pages["How we work"]["unchanged"] is True


def test_rest_brief_is_what_it_was_and_rules_is_asked_for(team):
    item = team["issue"]("Lockouts")
    client, sol = team["client"], team["sol"]
    brief = client.get(
        f"/issues/{item['id']}/work-context", params={"brief": "true"}, headers=sol
    )
    assert brief.status_code == 200 and "project" not in brief.json()
    with_rules = client.get(
        f"/issues/{item['id']}/work-context",
        params={"brief": "true", "rules": "true"},
        headers=sol,
    ).json()
    full = client.get(f"/issues/{item['id']}/work-context", headers=sol).json()
    assert with_rules["project"] == full["project"]
    assert {k: v for k, v in with_rules.items() if k != "project"} == brief.json()
    # rules alone changes nothing: the full packet already carries its project.
    alone = client.get(
        f"/issues/{item['id']}/work-context", params={"rules": "true"}, headers=sol
    ).json()
    assert alone == full


def test_a_project_the_seat_cannot_read_pages_of_sends_only_what_it_may_see(team):
    """Hidden reads as missing: a page in a space the seat cannot see is not
    in the rules, on the claim as on the read."""
    client = team["client"]
    private = client.post(
        "/spaces", json={"key": "SEC", "name": "Secret"}, headers=ADMIN
    )
    assert private.status_code == 201, private.text
    closed = client.put(
        f"/spaces/{private.json()['id']}/visibility",
        json={"visibility": "private"},
        headers=ADMIN,
    )
    assert closed.status_code == 200, closed.text
    hidden = client.post(
        f"/spaces/{private.json()['id']}/pages",
        json={"title": "Keys", "body": "ZEBRA-KEYS"},
        headers=ADMIN,
    )
    assert hidden.status_code == 201, hidden.text
    team["describe"](
        f"How we work: [[page:{team['conventions']['id']}]]. "
        f"Keys: [[page:{hidden.json()['id']}]]."
    )
    team["issue"]("Lockouts")
    claimed, _ = _call(team["session"](), "claim_next_ready", {})
    titles = [p["title"] for p in claimed["work"]["project"]["pages"]["items"]]
    assert titles == ["How we work"]
    assert "ZEBRA-KEYS" not in json.dumps(claimed)
