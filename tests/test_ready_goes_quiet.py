"""Work nothing has happened to is not offered as ready.

On a live instance the ready lane offered its busiest agent 44 issues, of which
34 were already finished and 7 no longer wanted: pickup would have handed out
finished work first. Nothing Athena records tells finished work from real work,
but of 1,165 claims only one took an issue idle for 14 days or more. So an issue
gone quiet is held back and listed, one comment offers it again, and a direct
claim always works (docs/plans/READY_QUIET_SPEC.md).
"""

from fastapi.testclient import TestClient
import pytest

from athena import config
from athena.core import db
from athena.mcp import hooks
from tests.support import add_user, as_user, bearer, bootstrap, make_app, onboard_agent

ADMIN = as_user(1)


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def world(tmp_path, clock):
    app, path = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        yield client, onboard_agent(client, email="w@e.com", name="worker"), clock, path


def _issue(client, title, *, to=None):
    fields = {} if to is None else {"assignee_id": to["user"]["id"]}
    made = client.post("/issues", json={"title": title, **fields}, headers=ADMIN)
    return ok(made, 201)["id"]


def _comment(client, issue_id, headers=ADMIN):
    sent = client.post(
        f"/issues/{issue_id}/comments", json={"body": "Still wanted."}, headers=headers
    )
    ok(sent, 201)


def _views(client, agent):
    """The ready lane, the query atom and what the desk holds back, which must
    tell one story: every issue here is in exactly one of the two lists."""
    desk = ok(client.get("/desk", headers=bearer(agent)))["work"]
    ready = [row["issue"]["id"] for row in desk["ready"]["items"]]
    atom = ok(client.get("/issues", params={"q": "is:ready"}, headers=bearer(agent)))
    assert sorted(row["id"] for row in atom["issues"]) == sorted(ready)
    assert desk["ready"]["total"] == len(ready)
    held = desk["waiting_on_operator"]["not_offered"]
    assert held["total"] == len(held["items"])
    quiet = [r["issue"]["id"] for r in held["items"] if r["reason"] == "gone_quiet"]
    atom = ok(client.get("/issues", params={"q": "is:quiet"}, headers=bearer(agent)))
    assert sorted(row["id"] for row in atom["issues"]) == sorted(quiet)
    return ready, {row["issue"]["id"]: row for row in held["items"]}


def _pickup(client, agent):
    return ok(client.post("/issues/claim-next", json={}, headers=bearer(agent)))


def test_pickup_takes_the_fresh_issue_over_an_older_quiet_one(world):
    client, worker, clock, _ = world
    old = _issue(client, "finished long ago", to=worker)
    clock.advance(days=14, seconds=1)
    new = _issue(client, "asked for today", to=worker)
    ready, held = _views(client, worker)
    assert ready == [new]
    assert held[old]["reason"] == "gone_quiet"
    assert _pickup(client, worker)["lease"]["issue_id"] == new


def test_an_issue_is_offered_until_the_full_time_has_passed(world):
    client, worker, clock, _ = world
    issue_id = _issue(client, "one", to=worker)
    clock.advance(days=14)
    assert _views(client, worker) == ([issue_id], {})
    clock.advance(seconds=1)
    ready, held = _views(client, worker)
    assert ready == [] and list(held) == [issue_id]


@pytest.mark.parametrize("act", ["comment", "own comment", "assign", "delegate"])
def test_anything_that_happens_to_it_offers_it_again(world, act):
    """Handing the issue out counts, not only work done on it: the stored
    last_work_at, which leaves assignment out, would hold back an issue the
    operator assigned a minute ago."""
    client, worker, clock, _ = world
    first = None if act == "assign" else worker
    issue_id = _issue(client, "one", to=first)
    clock.advance(days=40)
    if act == "comment":
        _comment(client, issue_id)
    elif act == "own comment":
        _comment(client, issue_id, bearer(worker))
    elif act == "assign":
        body = {"assignee_id": worker["user"]["id"]}
        ok(client.put(f"/issues/{issue_id}/assignee", json=body, headers=ADMIN))
    else:
        body = {"user_id": worker["user"]["id"]}
        ok(client.post(f"/issues/{issue_id}/delegate", json=body, headers=ADMIN), 201)
    assert _views(client, worker) == ([issue_id], {})


def test_a_direct_claim_takes_a_quiet_issue(world):
    client, worker, clock, _ = world
    issue_id = _issue(client, "one", to=worker)
    clock.advance(days=40)
    tag = client.get(f"/issues/{issue_id}", headers=bearer(worker)).headers["etag"]
    headers = {**bearer(worker), "If-Match": tag}
    ok(client.post(f"/issues/{issue_id}/claim", headers=headers), 201)


def test_work_that_waited_on_a_blocker_is_offered_when_the_blocker_closes(world):
    client, worker, clock, _ = world
    blocker = _issue(client, "first")
    waiting = _issue(client, "second", to=worker)
    link = {"target_ref": str(blocker), "relation": "blocked_by"}
    ok(client.post(f"/issues/{waiting}/links", json=link, headers=ADMIN), 201)
    clock.advance(days=40)
    ok(client.patch(f"/issues/{blocker}", json={"status": "done"}, headers=ADMIN))
    assert _views(client, worker) == ([waiting], {})
    # The blocker's close is one act, not a standing exemption.
    clock.advance(days=15)
    ready, held = _views(client, worker)
    assert ready == [] and list(held) == [waiting]


def test_an_imported_event_counts_from_when_it_arrived(world):
    client, worker, clock, path = world
    issue_id = _issue(client, "moved here from another workspace", to=worker)
    clock.advance(days=40)
    arrived = clock.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = db.connect(path)
    conn.execute(
        "INSERT INTO activity (actor_id, verb, target_kind, target_id, detail, "
        "created_at, imported_at) VALUES (1, 'commented', 'issue', ?, '', "
        "'2020-01-01 00:00:00', ?)",
        (issue_id, arrived),
    )
    conn.commit()
    conn.close()
    assert _views(client, worker) == ([issue_id], {})


def test_an_empty_pickup_and_the_idle_desk_say_what_went_quiet(world):
    client, worker, clock, _ = world
    empty = _pickup(client, worker)
    assert empty["reason"] == "nothing_ready" and empty["quiet_total"] == 0
    for title in ("one", "two"):
        _issue(client, title, to=worker)
    # Quiet, but not this account's to claim: neither counted nor listed.
    _issue(client, "someone else's", to=onboard_agent(client, email="o@e.com"))
    clock.advance(days=40)
    empty = _pickup(client, worker)
    assert empty["reason"] == "nothing_ready" and empty["quiet_total"] == 2
    desk = ok(client.get("/desk", headers=bearer(worker)))
    assert desk["work"]["waiting_on_operator"]["not_offered"]["quiet_total"] == 2
    why = desk["next"][0]["why"]
    assert "2 issues you could claim" in why and "14 days" in why


def test_a_question_nobody_answered_still_says_so_and_is_listed_first(world):
    """Going quiet must not relabel a question to the operator, nor push it off
    the end of a list the quiet rows fill."""
    client, worker, clock, _ = world
    quiet = _issue(client, "older", to=worker)
    asked = _issue(client, "asks the operator", to=worker)
    tag = client.get(f"/issues/{asked}", headers=bearer(worker)).headers["etag"]
    headers = {**bearer(worker), "If-Match": tag}
    lease = ok(client.post(f"/issues/{asked}/claim", headers=headers), 201)
    question = {
        "generation": lease["generation"],
        "reason": "needs_input",
        "attempted_work": "Read the specification.",
        "evidence": ["notes"],
        "blocking_question": "Which branch?",
        "resume_instructions": "Read the answer.",
    }
    sent = client.post(f"/issues/{asked}/yield", json=question, headers=bearer(worker))
    ok(sent, 201)
    clock.advance(days=40)
    _, held = _views(client, worker)
    assert list(held) == [asked, quiet]
    assert held[asked]["reason"] == "awaiting_answer"
    assert held[quiet]["reason"] == "gone_quiet"
    # The question is as old, and waits on an answer: it is not counted as quiet.
    assert _pickup(client, worker)["quiet_total"] == 1


def test_a_hidden_quiet_issue_is_not_counted(world):
    client, worker, clock, _ = world
    body = {"name": "Hidden", "key": "HID", "visibility": "private"}
    hidden = ok(client.post("/projects", json=body, headers=ADMIN), 201)
    made = {"title": "secret", "project_id": hidden["id"]}
    issue_id = ok(client.post("/issues", json=made, headers=ADMIN), 201)["id"]
    add_user(client, "p@e.com")
    clock.advance(days=40)
    assert _pickup(client, worker)["quiet_total"] == 0
    assert _views(client, worker) == ([], {}), issue_id


@pytest.mark.parametrize(
    ("days", "offered"), [(0, True), (60, True), (10**9, True), (30, False)]
)
def test_the_operator_sets_the_days_and_zero_turns_it_off(
    world, monkeypatch, days, offered
):
    client, worker, clock, _ = world
    monkeypatch.setattr(config, "READY_QUIET_DAYS", days)
    issue_id = _issue(client, "one", to=worker)
    clock.advance(days=40)
    ready, held = _views(client, worker)
    assert (ready == [issue_id]) is offered and (issue_id in held) is not offered


def test_a_session_that_starts_on_a_quiet_desk_is_told(world):
    """The start hook writes its own idle text and drops the desk's: it told a
    session with 25 quiet issues that nothing was queued and it could leave."""
    client, worker, clock, _ = world

    def told():
        desk = client.get("/desk", params={"lean": True}, headers=bearer(worker))
        return hooks.session_start_text(ok(desk))

    assert "is:quiet" not in told()
    _issue(client, "one", to=worker)
    clock.advance(days=40)
    assert "for a long time: 1 (search_work q=is:quiet)" in told()


def test_a_long_quiet_pile_shows_the_urgent_first_and_all_of_it_can_be_read(world):
    client, worker, clock, _ = world
    made = [_issue(client, f"issue {n}", to=worker) for n in range(25)]
    body = {"priority": "urgent"}
    ok(client.patch(f"/issues/{made[-1]}", json=body, headers=ADMIN))
    clock.advance(days=40)
    desk = ok(client.get("/desk", headers=bearer(worker)))["work"]
    held = desk["waiting_on_operator"]["not_offered"]
    assert held["quiet_total"] == 25 and held["clipped"]
    assert held["items"][0]["issue"]["id"] == made[-1]
    query = {"q": "is:quiet", "limit": 100}
    found = ok(client.get("/issues", params=query, headers=bearer(worker)))["issues"]
    assert sorted(row["id"] for row in found) == made


def test_a_desk_that_waits_on_a_blocker_still_names_what_went_quiet(world):
    client, worker, clock, _ = world
    _issue(client, "left lying", to=worker)
    blocker = _issue(client, "first")
    waiting = _issue(client, "second", to=worker)
    link = {"target_ref": str(blocker), "relation": "blocked_by"}
    ok(client.post(f"/issues/{waiting}/links", json=link, headers=ADMIN), 201)
    clock.advance(days=40)
    (move,) = ok(client.get("/desk", headers=bearer(worker)))["next"]
    assert move["arguments"]["target"] == blocker
    assert "1 issue you could claim is not offered" in move["why"]
