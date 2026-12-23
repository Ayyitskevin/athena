"""An agent may not close or archive an issue another account is working.

WHY: a lease says one account is on the issue. Two agents delegated the same
issue may both write it, and a close by the one without the claim ended the
other's work: its desk still said to go on, and nothing told it to stop.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from support import (
    ADMIN,
    bearer,
    bootstrap,
    events,
    lapse_lease,
    make_app,
    onboard_agent,
)


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def shared(tmp_path):
    """One issue delegated to two agents; the first holds it."""
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        holder = onboard_agent(client, email="holder@e.com", name="holder")
        rival = onboard_agent(client, email="rival@e.com", name="rival")
        issue = ok(client.post("/issues", json={"title": "shared"}, headers=ADMIN), 201)
        for agent in (holder, rival):
            ok(
                client.post(
                    f"/issues/{issue['id']}/delegate",
                    json={"user_id": agent["user"]["id"]},
                    headers=ADMIN,
                ),
                201,
            )
        claimed = ok(client.post("/issues/claim-next", headers=bearer(holder)))
        assert claimed["claimed"] is True
        yield client, db_file, issue["id"], holder, rival, claimed["lease"]


def close(client, issue_id, headers):
    return client.patch(f"/issues/{issue_id}", json={"status": "done"}, headers=headers)


def test_the_refusal_names_the_holder_and_changes_nothing(shared):
    client, db_file, issue_id, holder, rival, lease = shared
    before = len(events(db_file, "changed_status"))
    refused = close(client, issue_id, bearer(rival))
    assert refused.status_code == 409, refused.text
    body = refused.json()
    assert body["code"] == "claim_held"
    assert body["holder"] == {"id": holder["user"]["id"], "name": "holder"}
    assert body["expires_at"] == lease["expires_at"]
    # The generation is the holder's own proof of possession.
    assert lease["generation"] not in refused.text
    read = ok(client.get(f"/issues/{issue_id}", headers=bearer(holder)))
    assert read["status"] == "open"
    assert len(events(db_file, "changed_status")) == before


def test_only_the_close_is_refused(shared):
    # Two agents on one issue is a supported way to work: the rest still lands.
    client, _db, issue_id, _holder, rival, _lease = shared
    ok(
        client.post(
            f"/issues/{issue_id}/comments",
            json={"body": "it is already fixed"},
            headers=bearer(rival),
        ),
        201,
    )
    ok(
        client.patch(
            f"/issues/{issue_id}", json={"status": "in_progress"}, headers=bearer(rival)
        )
    )


def test_the_holder_closes_it_and_a_lapsed_claim_protects_nothing(clock, shared):
    client, db_file, issue_id, holder, rival, _lease = shared
    ok(close(client, issue_id, bearer(holder)))
    ok(client.patch(f"/issues/{issue_id}", json={"status": "open"}, headers=ADMIN))
    assert close(client, issue_id, bearer(rival)).status_code == 409
    # A crashed holder must not pin the issue open.
    lapse_lease(clock, db_file, issue_id)
    ok(close(client, issue_id, bearer(rival)))


def test_a_person_closes_it_and_the_holder_is_told_to_stop(shared):
    client, _db, issue_id, holder, _rival, lease = shared
    ok(close(client, issue_id, ADMIN))
    first = ok(client.get("/desk", headers=bearer(holder)))["next"][0]
    assert first["tool"] == "complete_claim"
    assert first["arguments"] == {
        "issue_id": issue_id,
        "generation": lease["generation"],
    }
    assert "closed" in first["why"] and "stop" in first["why"]
    # The move, as given, settles it: the desk asks nothing more of the holder.
    ok(
        client.post(
            f"/issues/{issue_id}/complete",
            json={"generation": lease["generation"]},
            headers=bearer(holder),
        )
    )
    moves = ok(client.get("/desk", headers=bearer(holder)))["next"]
    assert [move["tool"] for move in moves] == ["wait_for_events"]


def test_a_gated_agent_is_refused_before_it_asks_for_approval(shared):
    # Asking the operator to approve a close that would be refused anyway wastes
    # the question, and an approval spent on it would be gone.
    client, _db, issue_id, _holder, rival, _lease = shared
    ok(
        client.put(
            f"/approvals/policies/{rival['user']['id']}",
            json={"action_kind": "issue.close"},
            headers=ADMIN,
        )
    )
    refused = close(client, issue_id, bearer(rival))
    assert refused.status_code == 409 and refused.json()["code"] == "claim_held"
    assert ok(client.get("/approvals", headers=ADMIN)) == []


def test_undoing_a_reopen_is_a_close_and_is_refused_too(shared):
    client, db_file, issue_id, holder, rival, _lease = shared
    ok(close(client, issue_id, bearer(holder)))
    ok(
        client.patch(
            f"/issues/{issue_id}", json={"status": "open"}, headers=bearer(rival)
        )
    )
    reopened = max(e["id"] for e in events(db_file, "changed_status"))
    refused = client.post(f"/activity/{reopened}/undo", headers=bearer(rival))
    assert refused.status_code == 409, refused.text
    assert "claimed by holder" in refused.text
    read = ok(client.get(f"/issues/{issue_id}", headers=bearer(holder)))
    assert read["status"] == "open"


def test_a_rival_cannot_archive_it_either(clock, shared):
    # An archive hides the issue from every list and queue, which ends the
    # holder's work as surely as a close does.
    client, db_file, issue_id, holder, rival, lease = shared
    refused = client.post(f"/issues/{issue_id}/archive", headers=bearer(rival))
    assert refused.status_code == 409, refused.text
    body = refused.json()
    assert body["code"] == "claim_held" and "may not archive" in body["detail"]
    assert body["holder"] == {"id": holder["user"]["id"], "name": "holder"}
    assert body["expires_at"] == lease["expires_at"]
    read = ok(client.get(f"/issues/{issue_id}", headers=bearer(holder)))
    assert read["archived_at"] is None
    assert events(db_file, "archived") == []
    # A crashed holder does not keep it from being archived.
    lapse_lease(clock, db_file, issue_id)
    ok(client.post(f"/issues/{issue_id}/archive", headers=bearer(rival)))


def test_the_holder_may_archive_it_and_anyone_may_restore_it(shared):
    client, _db, issue_id, holder, rival, _lease = shared
    ok(client.post(f"/issues/{issue_id}/archive", headers=bearer(holder)))
    ok(client.post(f"/issues/{issue_id}/unarchive", headers=bearer(rival)))
    assert (
        client.post(f"/issues/{issue_id}/archive", headers=bearer(rival)).status_code
        == 409
    )


def test_undoing_a_restore_is_an_archive_and_is_refused_too(shared):
    client, db_file, issue_id, holder, rival, _lease = shared
    ok(client.post(f"/issues/{issue_id}/archive", headers=bearer(holder)))
    ok(client.post(f"/issues/{issue_id}/unarchive", headers=bearer(rival)))
    (restored,) = events(db_file, "unarchived")
    refused = client.post(f"/activity/{restored['id']}/undo", headers=bearer(rival))
    assert refused.status_code == 409, refused.text
    assert "claimed by holder" in refused.text


def test_a_person_archives_it_and_the_holder_is_told_to_stop(shared):
    client, _db, issue_id, holder, _rival, lease = shared
    ok(client.post(f"/issues/{issue_id}/archive", headers=ADMIN))
    first = ok(client.get("/desk", headers=bearer(holder)))["next"][0]
    assert first["tool"] == "complete_claim" and "is archived" in first["why"]
    ok(
        client.post(
            f"/issues/{issue_id}/complete",
            json={"generation": lease["generation"]},
            headers=bearer(holder),
        )
    )
