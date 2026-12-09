"""Page templates and the daily note.

A template is a page of a space carrying the template label; a page made from
it copies the body and never the label, and substitutes only the title and the
date. The daily note is one page a day in a space, the same page on a second
visit, started from the space's daily template when it has one.
"""

import datetime as dt

from fastapi.testclient import TestClient

from athena.core import db
from athena.main import create_app
from athena.mentor import page_templates

H1 = {"X-Athena-Actor": "1"}
GUIDE = "Fleet operating guide"


def _app(tmp_path, name="graph.db"):
    return create_app(tmp_path / name)


def _bootstrap(client):
    client.post("/users", json={"email": "a@e.com", "name": "Ann", "password": "pw"})


def _user(client, email):
    return client.post(
        "/users",
        json={"email": email, "name": email.split("@")[0], "password": "pw"},
        headers=H1,
    ).json()


def _login(client, email="a@e.com"):
    client.post("/login", data={"email": email, "password": "pw"})
    client.headers["X-CSRF-Token"] = client.cookies.get("athena_csrf", "")


def _agent(client, email="sol@e.com", scopes=("read", "docs:write")):
    return client.post(
        "/users/onboard_agent",
        json={"email": email, "name": "Sol", "scopes": list(scopes)},
        headers=H1,
    ).json()


def _bearer(onboarded):
    return {"Authorization": f"Bearer {onboarded['token']['token']}"}


def _space(client, key="S", name="Space"):
    return client.post("/spaces", json={"key": key, "name": name}, headers=H1).json()


def _page(client, space_id, title, body="", headers=H1):
    return client.post(
        f"/spaces/{space_id}/pages",
        json={"title": title, "body": body},
        headers=headers,
    ).json()


def _project(client, key="ATH"):
    return client.post("/projects", json={"key": key, "name": key}, headers=H1).json()


def _issue(client, project_id, title, body=""):
    return client.post(
        "/issues",
        json={"title": title, "body": body, "project_id": project_id},
        headers=H1,
    ).json()


# --- the mention rules (no database) ----------------------------------------


# --- mentions against a database --------------------------------------------


# --- taking a suggestion is an ordinary, audited edit ------------------------


# --- the ego graph ----------------------------------------------------------


# --- templates --------------------------------------------------------------


def _template_label(client):
    """The shared `template` label, created once. Label names are UNIQUE, so a
    second create is a 409 — the vocabulary is workspace-wide by design."""
    made = client.post(
        "/labels", json={"name": page_templates.TEMPLATE_LABEL}, headers=H1
    )
    if made.status_code == 201:
        return made.json()
    existing = client.get("/labels", headers=H1).json()
    return next(
        label
        for label in existing
        if label["name"].lower() == page_templates.TEMPLATE_LABEL
    )


def _make_template(client, space_id, title, body):
    page = _page(client, space_id, title, body)
    label = _template_label(client)
    client.post(
        f"/pages/{page['id']}/labels", json={"label_id": label["id"]}, headers=H1
    )
    return page


def test_a_template_is_just_a_labelled_page_in_this_space(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        here, elsewhere = _space(c, "A", "A"), _space(c, "B", "B")
        tmpl = _make_template(c, here["id"], "Postmortem", "## What happened")
        _make_template(c, elsewhere["id"], "Other", "x")
        _page(c, here["id"], "Ordinary", "not a template")
        listed = c.get(f"/spaces/{here['id']}/templates", headers=H1).json()
        # Scoped to the space: a template is offered where it is used.
        assert [p["id"] for p in listed] == [tmpl["id"]]


def test_a_page_from_a_template_copies_the_body_but_never_the_label(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        tmpl = _make_template(c, space["id"], "Postmortem", "## What happened\n")
        made = c.post(
            f"/spaces/{space['id']}/pages/from-template",
            json={"template_id": tmpl["id"], "title": "Outage 1"},
            headers=H1,
        ).json()
        assert made["body"] == "## What happened\n"
        # Inheriting the label would make every page from a template a template —
        # a self-replicating menu.
        assert made["labels"] == []
        assert [
            p["id"]
            for p in c.get(f"/spaces/{space['id']}/templates", headers=H1).json()
        ] == [tmpl["id"]]


def test_the_only_substitutions_are_title_and_date(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        tmpl = _make_template(
            c, space["id"], "T", "# {{title}} on {{ date }}\nowner: {{owner}}"
        )
        made = c.post(
            f"/spaces/{space['id']}/pages/from-template",
            json={"template_id": tmpl["id"], "title": "Outage 1"},
            headers=H1,
        ).json()
        assert made["body"].startswith(f"# Outage 1 on {page_templates.today()}")
        # An unknown variable is content, not an error and not a blank: the author
        # may well have meant it literally.
        assert "{{owner}}" in made["body"]


def test_a_page_that_is_not_a_template_is_refused(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        ordinary = _page(c, space["id"], "Ordinary", "x")
        resp = c.post(
            f"/spaces/{space['id']}/pages/from-template",
            json={"template_id": ordinary["id"], "title": "New"},
            headers=H1,
        )
        assert resp.status_code == 422


def test_a_template_from_another_space_is_refused(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        here, elsewhere = _space(c, "A", "A"), _space(c, "B", "B")
        foreign = _make_template(c, elsewhere["id"], "Other", "x")
        resp = c.post(
            f"/spaces/{here['id']}/pages/from-template",
            json={"template_id": foreign["id"], "title": "New"},
            headers=H1,
        )
        assert resp.status_code == 404


# --- the daily note ---------------------------------------------------------


def test_the_daily_note_is_the_same_page_on_a_second_visit(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        first = c.post(f"/spaces/{space['id']}/daily", headers=H1)
        second = c.post(f"/spaces/{space['id']}/daily", headers=H1)
        assert first.status_code == 201  # created
        assert second.status_code == 200  # found
        assert first.json()["id"] == second.json()["id"]
        # Named for the day it was opened. Not compared against page_templates
        # .today() here: a test running across a UTC midnight would compute a
        # different "today" than the server did and flake (test_today_is_utc
        # pins the UTC rule itself, against an explicit stamp).
        assert first.json()["title"] == second.json()["title"]
        assert dt.date.fromisoformat(first.json()["title"])


def test_revisiting_the_daily_note_writes_nothing_at_all(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        page = c.post(f"/spaces/{space['id']}/daily", headers=H1).json()
        trail = f"/activity?target_kind=page&target_id={page['id']}"
        before = c.get(trail, headers=H1).json()
        c.post(f"/spaces/{space['id']}/daily", headers=H1)
        after = c.get(trail, headers=H1).json()
        # Visiting is a read. Stamping an event per visit would turn a morning
        # habit into audit noise and make the trail lie about when it was created.
        assert len(after) == len(before)


def test_the_daily_note_starts_from_the_spaces_template_when_it_has_one(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        _make_template(
            c,
            space["id"],
            page_templates.DAILY_TEMPLATE_TITLE,
            "# {{date}}\n\n## Focus",
        )
        page = c.post(f"/spaces/{space['id']}/daily", headers=H1).json()
        # {{date}} fills with the note's own day — read from the created page, not
        # the test's clock, so a UTC midnight mid-test cannot flake this.
        assert page["body"] == f"# {page['title']}\n\n## Focus"


def test_a_space_with_no_template_still_gets_a_daily_note(tmp_path):
    with TestClient(_app(tmp_path)) as c:
        _bootstrap(c)
        space = _space(c)
        # The feature must not require setup the operator has not done yet.
        assert c.post(f"/spaces/{space['id']}/daily", headers=H1).json()["body"] == ""


def test_a_page_merely_named_like_the_daily_template_is_not_one(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        space = _space(c)
        # Named right, but never labelled. Two rules for "what is a template" is
        # how drift starts, so the label is the only rule.
        _page(c, space["id"], page_templates.DAILY_TEMPLATE_TITLE, "# not a template")
        assert c.post(f"/spaces/{space['id']}/daily", headers=H1).json()["body"] == ""


def test_today_is_utc(tmp_path):
    # Written down rather than papered over: Athena stores no per-user timezone,
    # and everything else durable here is UTC.
    stamp = dt.datetime(2026, 7, 27, 23, 30, tzinfo=dt.UTC)
    assert page_templates.today(stamp) == "2026-07-27"


# --- MCP reaches the same behaviour through REST ----------------------------


# --- the browser surfaces ---------------------------------------------------
#
# The browser routes are a separate implementation of the same rules — their own
# visibility gate, their own write guard, their own redirect. Testing only the
# REST twins would leave every one of those unexercised, which is exactly how a
# web route quietly stops passing the session user.


def _viewer(client, tmp_path, email="v@e.com", name="graph.db"):
    """A signed-up user demoted to the read-only role."""
    user = _user(client, email)
    conn = db.connect(tmp_path / name)
    try:
        conn.execute("UPDATE users SET role = 'viewer' WHERE id = ?", (user["id"],))
        conn.commit()
    finally:
        conn.close()
    return user


def test_the_browser_daily_note_opens_the_same_page_twice(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        space = _space(c)
    with TestClient(app) as browser:
        _login(browser)
        # The control is on the space page.
        assert "Open today" in browser.get(f"/mentor/spaces/{space['id']}").text
        first = browser.post(
            f"/mentor/spaces/{space['id']}/daily", follow_redirects=False
        )
        second = browser.post(
            f"/mentor/spaces/{space['id']}/daily", follow_redirects=False
        )
        assert first.status_code == 303
        assert first.headers["location"] == second.headers["location"]
        assert (
            browser.post(
                "/mentor/spaces/99999/daily", follow_redirects=False
            ).status_code
            == 404
        )


def test_the_browser_creates_a_page_from_a_template(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        space = _space(c)
        tmpl = _make_template(c, space["id"], "Postmortem", "## What happened")
        ordinary = _page(c, space["id"], "Ordinary", "x")
    with TestClient(app) as browser:
        _login(browser)
        # The picker only renders once the space actually has a template.
        assert (
            "New page from template"
            in browser.get(f"/mentor/spaces/{space['id']}").text
        )
        made = browser.post(
            f"/mentor/spaces/{space['id']}/pages/from-template",
            data={"template_id": tmpl["id"], "title": "Outage 1"},
            follow_redirects=False,
        )
        assert made.status_code == 303
        # The page renders Markdown, so the heading arrives as HTML.
        assert "<h2>What happened</h2>" in browser.get(made.headers["location"]).text
        # A title is required, and a non-template is refused by the command.
        assert (
            browser.post(
                f"/mentor/spaces/{space['id']}/pages/from-template",
                data={"template_id": tmpl["id"], "title": "   "},
            ).status_code
            == 400
        )
        assert (
            browser.post(
                f"/mentor/spaces/{space['id']}/pages/from-template",
                data={"template_id": ordinary["id"], "title": "Nope"},
            ).status_code
            == 422
        )
        assert (
            browser.post(
                "/mentor/spaces/99999/pages/from-template",
                data={"template_id": tmpl["id"], "title": "Nope"},
            ).status_code
            == 404
        )


def test_the_space_page_hides_the_template_picker_when_there_are_none(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        _bootstrap(c)
        space = _space(c)
    with TestClient(app) as browser:
        _login(browser)
        assert (
            "New page from template"
            not in browser.get(f"/mentor/spaces/{space['id']}").text
        )
