"""A user record never carries the password hash (Z9).

WHY: a record is what an actor is, what a route returns and what a template
renders. ``users.get_user`` selected every column, so every such record held
``password_hash``, and so did the actor a bearer token resolved to. It stayed
out of each answer only because that route's response model did not declare
it, and about 25 routes answer JSON with no model
(docs/plans/reports/repo-review-2026-12-08.md, B2). The hash is now read by
name, by the two callers that check a password.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from support import ADMIN, bootstrap, make_app, onboard_agent

from athena.core import db, sessions, tokens, users

HASH = "password_hash"


def _stored(conn, user_id: int) -> str | None:
    return conn.execute(
        "SELECT password_hash FROM users WHERE id = ?", (user_id,)
    ).fetchone()[0]


def test_no_way_of_reading_a_user_returns_the_hash(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        made = client.post(
            "/users",
            json={"email": "pat@e.com", "name": "Pat", "password": "a long password"},
            headers=ADMIN,
        )
        assert made.status_code == 201, made.text
        pat = made.json()["id"]
        token = client.post(
            "/tokens",
            json={"name": "cli", "scopes": ["read"]},
            headers={"X-Athena-Actor": str(pat)},
        )
        assert token.status_code == 201, token.text
        raw_token = token.json()["token"]

    conn = db.connect(db_file)
    try:
        assert _stored(conn, pat), "the account has a password; the test needs one"
        records = {
            "get_user": users.get_user(conn, pat),
            "get_users_by_ids": users.get_users_by_ids(conn, [pat])[pat],
            "get_user_by_email": users.get_user_by_email(conn, "pat@e.com"),
            "list_users": next(u for u in users.list_users(conn) if u["id"] == pat),
            "list_users, with password state": next(
                u for u in users.list_users(conn, password_state=True) if u["id"] == pat
            ),
            "set_role": users.set_role(conn, pat, "viewer", commit=True),
            "a bearer token's actor": tokens.resolve_token(conn, raw_token),
            "a browser session's user": sessions.resolve_session(
                conn, sessions.create_session(conn, pat)
            ),
        }
        for how, found in records.items():
            assert found is not None, how
            assert HASH not in found, f"{how} returned the password hash"
        # The state is on the one list that asks for it, as a yes or no.
        assert records["list_users, with password state"]["has_password"] is True
        assert "has_password" not in records["list_users"]
        assert "has_password" not in records["get_user"]
    finally:
        conn.close()


def test_the_hash_is_read_by_name_where_a_password_is_checked(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        made = client.post(
            "/users",
            json={"email": "pat@e.com", "name": "Pat", "password": "a long password"},
            headers=ADMIN,
        )
        pat = made.json()["id"]
        agent = onboard_agent(client)

    conn = db.connect(db_file)
    try:
        stored = _stored(conn, pat)
        assert users.stored_password_hash(conn, pat) == stored
        assert users.has_password(conn, pat) is True
        # An agent signs in with a token and has no password; nobody is nobody.
        assert users.stored_password_hash(conn, agent["user"]["id"]) is None
        assert users.has_password(conn, agent["user"]["id"]) is False
        assert users.stored_password_hash(conn, 10_000) is None

        # A login that matches hands back the record and, beside it, the hash
        # it matched, which the session is opened against.
        verified = users.verify_credentials(
            conn, email="pat@e.com", password="a long password"
        )
        assert verified is not None
        assert verified.password_hash == stored
        assert verified.user["id"] == pat and HASH not in verified.user
        assert (
            users.verify_credentials(conn, email="pat@e.com", password="wrong") is None
        )
    finally:
        conn.close()
