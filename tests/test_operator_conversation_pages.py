"""The operator's pages, where the hand already is (Q6 of
docs/plans/archive/CONVERSATION_SPEC.md).

WHY: in the mock run the operator could see a question and not answer it
there, could steer a run only from a page two links away and below two other
forms, signed in to a dashboard of zeros with no word on where to begin, and
found a new agent's one-time token under two unrelated panels with no box
around it. Each is held here by the page itself.
"""

from __future__ import annotations

import re

from fastapi.testclient import TestClient
from support import ADMIN, add_user, bearer, bootstrap, login, make_app, onboard_agent

from athena.web import render


def _ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def _flat(html: str) -> str:
    return " ".join(html.split())


def _visible(html: str) -> str:
    return _flat(re.sub(r"<[^>]*>", " ", html))


def _claimed(client, agent, title="format_price supports JPY", run=None):
    work = _ok(
        client.post(
            "/issues",
            json={"title": title, "assignee_id": agent["user"]["id"]},
            headers=ADMIN,
        ),
        201,
    )
    headers = bearer(agent, run=run)
    tag = client.get(f"/issues/{work['id']}", headers=headers).headers["etag"]
    lease = _ok(
        client.post(
            f"/issues/{work['id']}/claim", headers={**headers, "If-Match": tag}
        ),
        201,
    )
    return work, lease


def _ask(client, agent, issue_id, generation, question="Which rounding?"):
    return _ok(
        client.post(
            f"/issues/{issue_id}/yield",
            json={
                "generation": generation,
                "reason": "needs_input",
                "attempted_work": "Read the specification.",
                "evidence": ["notes"],
                "blocking_question": question,
                "resume_instructions": "Apply the answer.",
            },
            headers=bearer(agent),
        ),
        201,
    )


# ── Q6.1: answer a question where it is listed ──────────────────────────────


def test_a_listed_question_is_answered_from_the_panel(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        work, lease = _claimed(client, sol)
        _ask(client, sol, work["id"], lease["generation"])
        login(client, "a@e.com")

        page = _flat(client.get("/admin/agents").text)
        panel = page[page.index('id="questions"') :]
        assert "Which rounding?" in panel
        form = f'<form method="post" action="/aegis/issues/{work["id"]}/comments"'
        assert form in panel
        assert '<input type="hidden" name="return_to" value="questions">' in panel
        assert f'<label for="answer-{work["id"]}">Answer</label>' in panel

        posted = client.post(
            f"/aegis/issues/{work['id']}/comments",
            data={"body": "Half-even, like the others.", "return_to": "questions"},
            follow_redirects=False,
        )
        assert posted.status_code == 303
        assert posted.headers["location"] == "/admin/agents?answered=1#questions"

        landed = _flat(client.get("/admin/agents?answered=1").text)
        assert "Answered: your answer is a comment on the issue." in landed
        after = landed[landed.index('id="questions"') :]
        assert "answered, waiting on the agent" in after
        assert f'<label for="answer-{work["id"]}">Add to your answer</label>' in after
        # It is the issue's comment: the agent reads it with its handoff.
        comments = _ok(client.get(f"/issues/{work['id']}/comments", headers=ADMIN))
        assert [c["body"] for c in comments["comments"]] == [
            "Half-even, like the others."
        ]


def test_a_comment_form_cannot_choose_where_the_browser_lands(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        work = _ok(client.post("/issues", json={"title": "plain"}, headers=ADMIN), 201)
        login(client, "a@e.com")
        for return_to in (
            "",
            "https://evil.example/",
            "/admin/users",
            "//evil.example",
        ):
            posted = client.post(
                f"/aegis/issues/{work['id']}/comments",
                data={"body": "a note", "return_to": return_to},
                follow_redirects=False,
            )
            assert posted.status_code == 303
            assert posted.headers["location"] == f"/aegis/issues/{work['id']}"


# ── Q6.2: steer from the claim ──────────────────────────────────────────────


def test_a_claimed_issue_links_to_the_steer_form_for_its_holders_run(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        add_user(client, "member@e.com", name="Member")
        sol = onboard_agent(client)
        work, _lease = _claimed(client, sol, run="sol-run-1")
        untagged, _ = _claimed(client, sol, title="no run named")
        link = (
            '<a href="/aegis/activity/runs/sol-run-1/lineage#run-controls-heading">'
            "Steer or stop this run</a>"
        )

        login(client, "a@e.com")
        assert link in _flat(client.get(f"/aegis/issues/{work['id']}").text)
        # A claim made under no run has no run to steer.
        assert (
            "Steer or stop this run"
            not in client.get(f"/aegis/issues/{untagged['id']}").text
        )

        # The run's page puts the controls first, and says how they arrive.
        run_page = _flat(client.get("/aegis/activity/runs/sol-run-1/lineage").text)
        assert 'id="run-controls-heading"' in run_page
        assert "It is told on its next answer from Athena" in run_page
        assert (
            '<form method="post" action="/aegis/activity/runs/sol-run-1/controls">'
            in (run_page)
        )
        if 'id="record-learning-heading"' in run_page:
            assert run_page.index('id="run-controls-heading"') < run_page.index(
                'id="record-learning-heading"'
            )

        # Recording a steer says how it arrives, as the page does.
        sent = client.post(
            "/aegis/activity/runs/sol-run-1/controls",
            data={"kind": "steer", "payload": "Use plan B."},
            follow_redirects=False,
        )
        assert sent.status_code == 303
        assert "told+on+the+next+answer+Athena+gives+it" in sent.headers["location"]

        # The claim's own row in Mission Control links there too.
        mission = _flat(client.get("/admin/agents/runs").text)
        assert (
            '<a href="/aegis/activity/runs/sol-run-1/lineage#run-controls-heading">'
            "steer or stop</a>"
        ) in mission

        # A member reads the claim and is offered no steer: only an admin sends one.
        login(client, "member@e.com")
        assert (
            "Steer or stop this run"
            not in client.get(f"/aegis/issues/{work['id']}").text
        )


# ── Q6.3: an empty dashboard says where to start ────────────────────────────


def test_a_new_instance_says_where_to_start_until_it_has_an_agent_and_an_issue(
    tmp_path,
):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        add_user(client, "member@e.com", name="Member")
        login(client, "a@e.com")

        page = _flat(client.get("/aegis/dashboard").text)
        assert '<h2 id="start-here-heading">Start here</h2>' in page
        assert '<a href="/admin/agents#onboard">Onboard an agent</a>' in page
        assert '<a href="/aegis/issues/new">Create an issue</a>' in page
        start = page[page.index('id="start-here"') : page.index("Fleet attention")]
        assert 'data-tone="success">done</span>' not in start

        sol = onboard_agent(client)
        page = _flat(client.get("/aegis/dashboard").text)
        start = page[page.index('id="start-here"') : page.index("Fleet attention")]
        assert start.count('data-tone="success">done</span>') == 1

        _claimed(client, sol)
        assert "Start here" not in client.get("/aegis/dashboard").text

    other, _ = make_app(tmp_path, "member.db")
    with TestClient(other) as client:
        bootstrap(client)
        add_user(client, "member@e.com", name="Member")
        login(client, "member@e.com")
        # The steps are an administrator's to take; a member is not shown them.
        assert "Start here" not in client.get("/aegis/dashboard").text


# ── Q6.4: a new token is shown first, in a panel ────────────────────────────


def test_a_new_agents_token_is_the_first_panel_on_the_page(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        login(client, "a@e.com")
        made = client.post(
            "/admin/agents/onboard",
            data={"email": "sol@e.com", "name": "Sol", "scope_read": "on"},
        )
        assert made.status_code == 201, made.text
        page = _flat(made.text)
        token = re.search(r'<pre class="token-secret">(ath_[^<]+)</pre>', page)
        assert token is not None
        panel = page[page.index('<section class="panel" id="onboarded"') :]
        assert '<h2 id="onboarded-heading">Agent onboarded: Sol</h2>' in panel
        assert '<div class="panel-body">' in panel
        assert f'data-copy-command="{token.group(1)}">Copy token</button>' in panel
        assert ">Copy configuration</button>" in panel
        assert "assign it to Sol" in panel
        # First: above every other panel of the page, questions included.
        assert page.index('id="onboarded"') < page.index('id="questions"')
        assert page.index('id="onboarded"') < page.index('id="onboard"')
        assert page.count('<section class="panel"') >= 2
        assert page.index('<section class="panel"') == page.index(
            '<section class="panel" id="onboarded"'
        )


# ── Q6.5: words for the last raw identifiers ────────────────────────────────


def test_a_completion_reads_as_words_and_keeps_its_generation_in_the_title(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        work, lease = _claimed(client, sol)
        _ok(
            client.post(
                f"/issues/{work['id']}/complete",
                json={
                    "generation": lease["generation"],
                    "verdict": "PASS",
                    "results": [{"condition": "it prints", "state": "met", "note": ""}],
                },
                headers=bearer(sol),
            )
        )
        login(client, "a@e.com")
        page = client.get(f"/aegis/issues/{work['id']}").text
        assert lease["generation"] not in _visible(page)
        assert f'<span title="generation {lease["generation"]}' in _flat(page)
        assert "completed the claim" in _visible(page)


def test_a_completion_with_no_readable_report_is_shown_whole():
    # Nothing is dropped: only a header that is the generation alone is hidden.
    plain = render.completion_parts({"verb": "claim_completed", "detail": "by hand"})
    assert plain == {"header": "by hand", "shown": "by hand", "report": None}


def test_approval_rows_and_unworded_verbs_read_as_words(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        _ok(
            client.put(
                f"/approvals/policies/{sol['user']['id']}",
                json={"action_kind": "issue.close"},
                headers=ADMIN,
            )
        )
        parent = _ok(
            client.post("/issues", json={"title": "outcome"}, headers=ADMIN), 201
        )
        work = _ok(
            client.post(
                "/issues",
                json={"title": "slice", "assignee_id": sol["user"]["id"]},
                headers=ADMIN,
            ),
            201,
        )
        _ok(
            client.put(
                f"/issues/{work['id']}/parent",
                json={"parent_id": parent["id"]},
                headers=ADMIN,
            )
        )
        asked = client.patch(
            f"/issues/{work['id']}", json={"status": "done"}, headers=bearer(sol)
        )
        assert asked.status_code == 202, asked.text
        _ok(
            client.post(
                f"/approvals/{asked.json()['approval']['id']}/decision",
                json={"decision": "send_back", "note": "Add a test first."},
                headers=ADMIN,
            )
        )
        login(client, "a@e.com")
        history = _visible(client.get(f"/aegis/issues/{work['id']}/history").text)
        assert "asked for approval issue.close" in history
        assert "sent back, to be asked again issue.close" in history
        for raw in ("approval_requested", "approval_sent_back", "set_parent"):
            assert raw not in history, raw
        assert "set parent" in history


def test_a_claims_row_link_says_where_it_goes(tmp_path):
    from athena.aegis import fleet_attention

    rows = fleet_attention.LINK_WORDS
    assert rows["claim_needs_attention"] == "Runs of this agent"
    # Every signal with its own link words is a known signal.
    assert set(rows) <= set(fleet_attention.RANKING_SIGNALS)
