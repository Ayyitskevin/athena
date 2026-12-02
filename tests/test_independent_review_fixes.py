"""What an independent security review of c848170 found, each proven closed.

A1  A removed account signed in again through SSO, and a session it already held
    still resolved.
A2  A password login racing a reset could open a session on the old password,
    and its legacy-hash upgrade could overwrite the reset.
V1  The download authorized one attachment row and served the bytes of another
    read (an id reused between the two); and the space export inlined any
    attachment a page named, whoever was exporting.
B1  A webhook's whole URL, credentials and all, went into the audit log that
    every other webhook is sent.
H   Hidden work showed through what an agent sees: whether a parent waits on
    its owner, the work query's has: atoms, and the moment and count of the
    children_done notice. These are tested through the REST surface athena-mcp
    calls, with the agent's own token.
"""

from __future__ import annotations

import base64
import json

from fastapi.testclient import TestClient
import pytest

from athena import config
from athena.core import (
    activity,
    attachments,
    db,
    oidc_flow,
    passwords,
    sessions,
    users,
    webhook_commands,
    webhooks,
)
from support import (
    ADMIN,
    PASSWORD,
    add_user,
    bearer,
    bootstrap,
    events,
    make_app,
    mcp_server_for,
    mcp_sessions,
    onboard_agent,
    run_agents,
)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAYAAACp8Z5+AAAAHElEQVQI12P8z8Dwn4"
    "EIwESMolGFowpHFQ4hhQBHbgQ2r6HxAgAAAABJRU5ErkJggg=="
)

_DISCOVERY = {
    "issuer": "https://idp.example.com",
    "authorization_endpoint": "https://idp.example.com/authorize",
    "token_endpoint": "https://idp.example.com/token",
    "jwks_uri": "https://idp.example.com/jwks",
}


# --- A1: removal ends access, whatever still vouches for the person ----------


def _enable_sso(monkeypatch, *, sub: str, email: str) -> None:
    monkeypatch.setattr(config, "OIDC_ISSUER", _DISCOVERY["issuer"])
    monkeypatch.setattr(config, "OIDC_CLIENT_ID", "athena-client")
    monkeypatch.setattr(config, "OIDC_CLIENT_SECRET", "shh")
    monkeypatch.setattr(
        config, "OIDC_REDIRECT_URL", "https://app.example.com/auth/callback"
    )
    monkeypatch.setattr(config, "OIDC_ALLOWED_DOMAINS", ())
    claims = {"sub": sub, "email": email, "email_verified": True, "name": "Rae"}
    monkeypatch.setattr(oidc_flow, "discover", lambda issuer: _DISCOVERY)
    monkeypatch.setattr(oidc_flow, "exchange_code", lambda *a, **k: {"id_token": "t"})
    monkeypatch.setattr(oidc_flow, "verify_id_token", lambda *a, **k: claims)


def _sso_sign_in(client: TestClient):
    started = client.get("/login/sso", follow_redirects=False)
    assert started.status_code == 302, started.text
    state = client.cookies.get("athena_oidc_state")
    return client.get(f"/auth/callback?code=c&state={state}", follow_redirects=False)


def test_a_removed_account_cannot_sign_in_again_through_sso(tmp_path, monkeypatch):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        _enable_sso(monkeypatch, sub="rae-1", email="rae@acme.com")
        first = _sso_sign_in(client)
        assert first.status_code == 303 and first.cookies.get("athena_session")
        conn = db.connect(db_file)
        try:
            rae = users.get_user_by_email(conn, "rae@acme.com")
        finally:
            conn.close()
        assert rae is not None

        removed = client.post(f"/users/{rae['id']}/remove", json={}, headers=ADMIN)
        assert removed.status_code == 200, removed.text

        # The identity provider still accepts Rae; Athena does not.
        client.cookies.clear()
        again = _sso_sign_in(client)
        assert again.status_code == 400
        assert "SSO sign-in failed." in again.text
        assert not again.cookies.get("athena_session")
        conn = db.connect(db_file)
        try:
            held = conn.execute(
                "SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?", (rae["id"],)
            ).fetchone()["n"]
        finally:
            conn.close()
        assert held == 0


def test_a_removed_account_that_never_used_sso_is_refused_not_a_500(
    tmp_path, monkeypatch
):
    """Removal hides an account from email lookup, but the email stays its own.
    SSO tried to provision a new account under it and the unique email refused
    the insert: a 500 that said a removed account holds this address."""
    app, db_file = make_app(tmp_path)
    with TestClient(app, raise_server_exceptions=False) as client:
        bootstrap(client)
        bo = add_user(client, "bo@acme.com")
        removed = client.post(f"/users/{bo['id']}/remove", json={}, headers=ADMIN)
        assert removed.status_code == 200, removed.text
        _enable_sso(monkeypatch, sub="bo-1", email="bo@acme.com")
        answer = _sso_sign_in(client)
        assert answer.status_code == 400
        assert "SSO sign-in failed." in answer.text
        assert not answer.cookies.get("athena_session")
    conn = db.connect(db_file)
    try:
        # The administrator and the removed account: nothing new was provisioned.
        assert users.count_users(conn) == 2
    finally:
        conn.close()


def test_a_removed_account_opens_no_session_and_resolves_none_it_holds(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        uid = add_user(client, "b@e.com")["id"]
    conn = db.connect(db_file)
    try:
        held = sessions.create_session(conn, uid)
        assert held is not None and sessions.resolve_session(conn, held) is not None
        # Stamped removed outside the command (which also revokes sessions): the
        # session it still holds resolves to nobody, and no new one opens.
        users.set_removed(conn, uid, True, commit=True)
        assert sessions.resolve_session(conn, held) is None
        assert sessions.create_session(conn, uid) is None
    finally:
        conn.close()


# --- A2: a reset that lands during a login wins ------------------------------


def _legacy_account(client: TestClient, db_file, raw: str) -> int:
    uid = add_user(client, "b@e.com", password=raw)["id"]
    conn = db.connect(db_file)
    try:
        legacy = passwords._encode_password(raw, marker=None)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (legacy, uid))
        conn.commit()
        return uid
    finally:
        conn.close()


def test_a_reset_during_the_legacy_upgrade_is_not_overwritten(tmp_path, monkeypatch):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        uid = _legacy_account(client, db_file, "old password")
    reset = passwords.hash_password("new password")
    upgrade = passwords.rehash_verified_legacy_password

    def reset_lands_meanwhile(raw: str) -> str:
        other = db.connect(db_file)
        try:
            other.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?", (reset, uid)
            )
            other.commit()
        finally:
            other.close()
        return upgrade(raw)

    monkeypatch.setattr(
        passwords, "rehash_verified_legacy_password", reset_lands_meanwhile
    )
    conn = db.connect(db_file)
    try:
        found = users.verify_credentials(conn, email="b@e.com", password="old password")
        stored = users.get_user(conn, uid)["password_hash"]
    finally:
        conn.close()
    assert found is None
    assert stored == reset


def test_a_login_whose_password_was_reset_meanwhile_opens_no_session(
    tmp_path, monkeypatch
):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        uid = add_user(client, "b@e.com", password="old password")["id"]
        verify = users.verify_credentials

        def verified_then_reset(conn, *, email, password):
            user = verify(conn, email=email, password=password)
            other = db.connect(db_file)
            try:
                other.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (passwords.hash_password("new password"), uid),
                )
                other.commit()
            finally:
                other.close()
            return user

        monkeypatch.setattr(users, "verify_credentials", verified_then_reset)
        answer = client.post(
            "/login",
            data={"email": "b@e.com", "password": "old password"},
            follow_redirects=False,
        )
        assert answer.status_code == 401
        assert not answer.cookies.get("athena_session")
        conn = db.connect(db_file)
        try:
            opened = conn.execute(
                "SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?", (uid,)
            ).fetchone()["n"]
        finally:
            conn.close()
        assert opened == 0


# --- V1: the row authorized is the row served --------------------------------


def _attach_dir(tmp_path, monkeypatch) -> None:
    attach = tmp_path / "attach"
    attach.mkdir()
    monkeypatch.setattr(config, "ATTACH_DIR", str(attach))


def _private_issue_image(client: TestClient) -> tuple[int, int]:
    project = client.post(
        "/projects", json={"key": "SEC", "name": "Secret"}, headers=ADMIN
    ).json()
    client.put(
        f"/projects/{project['id']}/visibility",
        json={"visibility": "private"},
        headers=ADMIN,
    )
    issue = client.post(
        "/issues",
        json={"title": "Classified", "project_id": project["id"]},
        headers=ADMIN,
    ).json()
    stored = client.post(
        f"/issues/{issue['id']}/attachments",
        files={"file": ("plan.png", PNG, "image/png")},
        headers=ADMIN,
    )
    assert stored.status_code == 201, stored.text
    return project["id"], stored.json()["id"]


def test_a_download_reads_its_row_once(tmp_path, monkeypatch):
    _attach_dir(tmp_path, monkeypatch)
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        _, attachment_id = _private_issue_image(client)

        def second_read(*_args, **_kwargs):
            raise AssertionError("the download read its attachment twice")

        monkeypatch.setattr(attachments, "get", second_read)
        monkeypatch.setattr(attachments, "get_stored_name", second_read)
        served = client.get(f"/attachments/{attachment_id}", headers=ADMIN)
        assert served.status_code == 200 and served.content == PNG
        assert client.get("/attachments/999999", headers=ADMIN).status_code == 404


def test_the_export_inlines_only_attachments_the_exporter_can_see(
    tmp_path, monkeypatch
):
    """A page in a public space can name any attachment id. Exported by someone
    who cannot see the private issue that holds it, the image stays the dead link
    it is on the page; exported by someone who can, it is inlined."""
    _attach_dir(tmp_path, monkeypatch)
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        _, attachment_id = _private_issue_image(client)
        space = client.post(
            "/spaces", json={"key": "DOC", "name": "Handbook"}, headers=ADMIN
        ).json()
        client.post(
            f"/spaces/{space['id']}/pages",
            json={"title": "Lure", "body": f"![x](/attachments/{attachment_id})"},
            headers=ADMIN,
        )
        url = f"/mentor/spaces/{space['id']}/export.html"

        theirs = TestClient(app).get(url)
        assert theirs.status_code == 200
        assert "data:image/png;base64," not in theirs.text
        assert f"/attachments/{attachment_id}" in theirs.text

        client.post("/login", data={"email": "a@e.com", "password": PASSWORD})
        mine = client.get(url).text
        assert "data:image/png;base64," in mine


def test_deleting_an_attachment_row_reads_it_once(tmp_path, monkeypatch):
    _attach_dir(tmp_path, monkeypatch)
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        _, attachment_id = _private_issue_image(client)
    monkeypatch.setattr(attachments, "get_stored_name", None)
    conn = db.connect(db_file)
    try:
        removed = attachments.delete_row(conn, attachment_id)
        assert removed is not None and removed[0]["id"] == attachment_id
        assert attachments.delete_row(conn, attachment_id) is None
    finally:
        conn.rollback()
        conn.close()


# --- B1: where a webhook points, never its credential ------------------------


@pytest.mark.parametrize(
    ("url", "where"),
    [
        (
            "https://user:pw@93.184.216.34:8443/T0/B1/s3cr3t?token=abc#f",
            "https://93.184.216.34:8443",
        ),
        (
            "https://Hooks.Example.com/services/T0/B1/s3cr3t",
            "https://hooks.example.com",
        ),
        ("http://[2001:db8::1]:9000/x?k=v", "http://[2001:db8::1]:9000"),
        ("https://93.184.216.34:notaport/x", "(a URL that does not parse)"),
        ("no scheme at all", "(a URL that does not parse)"),
    ],
)
def test_a_destination_keeps_scheme_host_and_port_only(url, where):
    assert webhook_commands.destination(url) == where


def test_a_webhook_credential_reaches_no_audit_row_and_no_other_webhook(tmp_path):
    secret_url = "https://user:pw@93.184.216.34:8443/T0/B1/s3cr3t?token=abc"
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        watcher = client.post(
            "/webhooks", json={"url": "https://93.184.216.34/watch"}, headers=ADMIN
        )
        assert watcher.status_code == 201, watcher.text
        made = client.post("/webhooks", json={"url": secret_url}, headers=ADMIN)
        assert made.status_code == 201, made.text
        hook = made.json()["id"]
        client.patch(f"/webhooks/{hook}", json={"active": False}, headers=ADMIN)
        assert client.delete(f"/webhooks/{hook}", headers=ADMIN).status_code == 204

    (registered,) = [
        row
        for row in events(db_file, webhook_commands.VERB_REGISTERED)
        if row["target_id"] == hook
    ]
    assert registered["detail"] == "https://93.184.216.34:8443"
    conn = db.connect(db_file)
    try:
        rows = activity.list_events(conn, after_id=0, limit=500)
        sent = [webhooks._event_payload(row) for row in rows]
    finally:
        conn.close()
    for leaked in ("user:pw", "pw@", "s3cr3t", "token=abc", "/T0/"):
        assert all(leaked not in str(row["detail"]) for row in rows), leaked
        assert all(leaked not in str(payload) for payload in sent), leaked


# --- H: hidden work does not show through an agent's reads -------------------


def _hierarchy(client: TestClient, sol: dict) -> dict[str, int]:
    """A private project the agent is not in, and backlog work around it:

    ``done_mixed``     assigned to the agent; one backlog child closed, one
                       hidden child open.
    ``hidden_only``    assigned to the agent; its only child is hidden, closed.
    ``hidden_parent``  a backlog issue whose parent is hidden.
    ``hidden_blocked`` a backlog issue blocked only by a hidden issue.
    """
    project = client.post(
        "/projects", json={"key": "SEC", "name": "Secret"}, headers=ADMIN
    ).json()["id"]
    client.put(
        f"/projects/{project}/visibility",
        json={"visibility": "private"},
        headers=ADMIN,
    )

    def issue(title, **fields):
        made = client.post("/issues", json={"title": title, **fields}, headers=ADMIN)
        assert made.status_code == 201, made.text
        return made.json()["id"]

    def close(issue_id):
        tag = client.get(f"/issues/{issue_id}", headers=ADMIN).headers["ETag"]
        done = client.patch(
            f"/issues/{issue_id}",
            json={"status": "done"},
            headers={**ADMIN, "If-Match": tag},
        )
        assert done.status_code == 200, done.text

    agent = sol["user"]["id"]
    ids = {
        "done_mixed": issue("Mixed parent", assignee_id=agent),
        "hidden_only": issue("Parent of hidden work", assignee_id=agent),
        "hidden_parent_of": issue("Hidden parent", project_id=project),
        "hidden_blocker": issue("Hidden blocker", project_id=project),
        "hidden_blocked": issue("Blocked by hidden work"),
    }
    ids["visible_child"] = issue("Visible child", parent_id=ids["done_mixed"])
    ids["hidden_open"] = issue(
        "Hidden open child", parent_id=ids["done_mixed"], project_id=project
    )
    ids["hidden_closed"] = issue(
        "Hidden closed child", parent_id=ids["hidden_only"], project_id=project
    )
    ids["hidden_parent"] = issue("Child of hidden", parent_id=ids["hidden_parent_of"])
    linked = client.post(
        f"/issues/{ids['hidden_blocker']}/links",
        json={"target_ref": str(ids["hidden_blocked"]), "relation": "blocks"},
        headers=ADMIN,
    )
    assert linked.status_code == 201, linked.text
    close(ids["hidden_closed"])
    close(ids["visible_child"])
    return ids


def _matches(client: TestClient, query: str, headers) -> set[int]:
    answer = client.get("/issues", params={"q": query, "limit": 100}, headers=headers)
    assert answer.status_code == 200, answer.text
    return {row["id"] for row in answer.json()["issues"]}


def test_has_atoms_ask_only_about_issues_the_caller_can_see(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        ids = _hierarchy(client, sol)
        agent = bearer(sol)

        children = _matches(client, "has:children is:open", agent)
        assert ids["done_mixed"] in children
        assert ids["hidden_only"] not in children
        assert ids["hidden_only"] in _matches(client, "-has:children", agent)
        assert ids["hidden_parent"] not in _matches(client, "has:parent", agent)
        assert ids["hidden_blocked"] not in _matches(client, "has:blockers", agent)
        counted = client.get(
            "/issues/query/count", params={"q": "has:children"}, headers=agent
        ).json()
        assert counted["matched"] == 1

        # The operator sees all of it, and the atoms say so.
        assert ids["hidden_only"] in _matches(client, "has:children", ADMIN)
        assert ids["hidden_parent"] in _matches(client, "has:parent", ADMIN)
        assert ids["hidden_blocked"] in _matches(client, "has:blockers", ADMIN)

        # Signed out, with no public project, only backlog work is weighed.
        anonymous = TestClient(app)
        assert ids["hidden_only"] not in _matches(anonymous, "has:children", {})


def test_whether_a_parent_waits_on_its_owner_is_weighed_by_what_they_see(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        ids = _hierarchy(client, sol)

        lane = client.get("/desk", headers=bearer(sol)).json()["work"][
            "sub_issues_done"
        ]
        listed = {item["issue"]["id"] for item in lane["items"]}
        # Every sub-issue the agent can see is closed: listed, though a hidden
        # one is open. A parent whose only sub-issues are hidden is not.
        assert listed == {ids["done_mixed"]} and lane["total"] == 1


def test_children_done_is_told_only_when_every_child_is_readable_with_the_parent(
    tmp_path,
):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        ids = _hierarchy(client, sol)
        # hidden_only's one child closed and done_mixed's visible child closed:
        # neither parent is told, since their children reach a private project.
        assert events(db_file, "children_done") == []

        parent = client.post(
            "/issues", json={"title": "All in the open"}, headers=ADMIN
        ).json()["id"]
        child = client.post(
            "/issues", json={"title": "Open child", "parent_id": parent}, headers=ADMIN
        ).json()["id"]
        tag = client.get(f"/issues/{child}", headers=ADMIN).headers["ETag"]
        client.patch(
            f"/issues/{child}",
            json={"status": "done"},
            headers={**ADMIN, "If-Match": tag},
        )
        (told,) = events(db_file, "children_done")
        assert told["target_id"] == parent and told["detail"] == "all 1 sub-issues done"
        assert ids["done_mixed"] != parent


def test_an_agent_over_mcp_learns_nothing_of_the_hidden_hierarchy(tmp_path):
    """The same reads through athena-mcp's own tools, in an MCP session with the
    agent's printed config, as a model makes them."""
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        sol = onboard_agent(client)
        ids = _hierarchy(client, sol)
        server = mcp_server_for(app, sol, run_id="independent-review")

        async def ask() -> tuple[set[int], set[int], set[int]]:
            async with mcp_sessions(server) as (session,):

                async def found(query: str) -> set[int]:
                    result = await session.call_tool("search_work", {"q": query})
                    answer = json.loads(
                        "".join(getattr(block, "text", "") for block in result.content)
                    )
                    assert not result.isError, answer
                    return {row["id"] for row in answer["items"]}

                return (
                    await found("has:children"),
                    await found("has:parent"),
                    await found("has:blockers"),
                )

        children, parents, blocked = run_agents(ask())
        assert children == {ids["done_mixed"]}
        assert ids["hidden_parent"] not in parents
        assert ids["hidden_blocked"] not in blocked
