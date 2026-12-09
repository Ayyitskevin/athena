"""An id filter on the issue list takes a whole number SQLite can hold, or nothing.

WHY: SQLite coerces. A filter value of ``True``, ``1.0`` or ``"1"`` compares
equal to the id 1, and one outside the 64-bit range cannot be bound at all.
The issue list and the ranked issue search filter by assignee, project and
sprint, so a value that is not a storable whole number matches nothing in the
data layer and is refused as the caller's error at the HTTP boundary. It is
never widened into "every issue" and never coerced into somebody's id.
"""

from fastapi.testclient import TestClient

from athena.aegis import issues
from athena.core import db
from athena.main import create_app

H1 = {"X-Athena-Actor": "1"}


def _admin(client):
    client.post(
        "/users",
        json={"email": "a@e.com", "name": "Alice", "password": "pw"},
    )


def test_list_issues_rejects_invalid_direct_filter_ids_without_sqlite_coercion(
    tmp_path,
):
    conn = db.connect(tmp_path / "direct-query.db")
    db.migrate(conn)
    conn.execute("INSERT INTO users (email, name) VALUES ('a@e.com', 'Alice')")
    conn.commit()
    issues.create_issue(conn, title="must not leak", body="", created_by=1, commit=True)
    try:
        assert len(issues.list_issues(conn)) == 1
        invalid_values = (
            True,
            False,
            -1,
            -(1 << 63) - 1,
            issues.MAX_SQLITE_INTEGER + 1,
            1.0,
            "1",
        )
        for field_name in ("assignee_id", "project_id", "sprint_id"):
            for value in invalid_values:
                assert issues.list_issues(conn, **{field_name: value}) == []
            for value in (0, issues.MAX_SQLITE_INTEGER):
                assert issues.list_issues(conn, **{field_name: value}) == []
    finally:
        conn.close()


def test_ranked_issue_search_rejects_unbindable_assignee_at_http_boundary(tmp_path):
    # WHY: /issues and /issues/search share assignee semantics. Both should reject
    # an unbindable id as caller error, while exact SQLite bounds remain safe.
    with TestClient(create_app(tmp_path / "search-boundary.db")) as client:
        _admin(client)
        assert (
            client.get(
                "/issues/search",
                params={"q": "nothing", "assignee": issues.MAX_SQLITE_INTEGER},
            ).status_code
            == 200
        )
        for invalid in (-1, issues.MAX_SQLITE_INTEGER + 1):
            assert (
                client.get(
                    "/issues/search",
                    params={"q": "nothing", "assignee": invalid},
                ).status_code
                == 422
            )
