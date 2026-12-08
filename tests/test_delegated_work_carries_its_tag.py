"""A delegated issue is listed with the tag a claim of it takes (Z7).

WHY: ``delegations.py`` builds every delegated row with ``issue_etag``, and the
desk's delegation lane sends it. ``GET /delegations/me`` declared its rows
with a model that did not name the field, so FastAPI dropped it there, and MCP's
``list_my_delegated_work`` reads that route. A seat paging past what its desk
shows got rows it could claim only after reading each issue for its tag
(docs/plans/reports/repo-review-2026-12-08.md, B1). The field was never
missing from the code, only from the answer.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

from athena.mcp.client import AthenaClient


def test_a_delegated_row_can_be_claimed_with_the_tag_it_carries(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        seat = bearer(sol)
        issue = client.post("/issues", json={"title": "Budgets"}, headers=ADMIN).json()
        delegated = client.post(
            f"/issues/{issue['id']}/delegate",
            json={"user_id": sol["user"]["id"]},
            headers=ADMIN,
        )
        assert delegated.status_code in (200, 201), delegated.text

        listed = client.get("/delegations/me", headers=seat)
        assert listed.status_code == 200, listed.text
        (row,) = listed.json()["items"]
        current = client.get(f"/issues/{issue['id']}", headers=seat).headers["etag"]
        assert row["issue_etag"] == current

        # The tool an agent calls answers the same row.
        client.headers.update(seat)
        (over_mcp,) = AthenaClient(client=client).list_my_delegated_work()["items"]
        assert over_mcp["issue_etag"] == current

        # And the tag is enough: no read of the issue comes between.
        claimed = client.post(
            f"/issues/{issue['id']}/claim",
            json={},
            headers={**seat, "If-Match": row["issue_etag"]},
        )
        assert claimed.status_code == 201, claimed.text


def test_the_ready_pickup_names_the_tag_once_beside_the_lease(tmp_path):
    """The claim inside a pickup put the tag in its lease too; the pickup's
    model declares it beside the lease, so the inner copy was dropped on the
    way out. It is no longer made."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        seat = bearer(sol)
        issue = client.post(
            "/issues",
            json={"title": "Budgets", "assignee_id": sol["user"]["id"]},
            headers=ADMIN,
        ).json()
        picked = client.post("/issues/claim-next", json={}, headers=seat)
        assert picked.status_code in (200, 201), picked.text
        answer = picked.json()
        assert answer["claimed"] is True and answer["issue"]["id"] == issue["id"]
        assert "issue_etag" not in answer["lease"]
        assert (
            answer["issue_etag"]
            == client.get(f"/issues/{issue['id']}", headers=seat).headers["etag"]
        )
