"""Live rollups: how far along a parent issue is, from its children.

Computed at read time, gated by the viewer, and saying out loud what was left
out. Each layer is exercised where it lives: the arithmetic against a real
database, visibility over real HTTP, and the embed through the same resolver a
page uses.

The bug this suite exists to keep dead: the rollup's GROUP BY once bound to the
LEFT JOINed ``project_statuses.category`` column instead of its own aliased
expression, which collapsed every backlog child into a single group and reported
one child's category for all of them — a parent with one done child out of two
read "2/2 done".
"""

from fastapi.testclient import TestClient
import pytest

from athena.aegis import issues, projects, rollups
from athena.core import db
from athena.main import create_app

H1 = {"X-Athena-Actor": "1"}
PASSWORD = "pw-long-enough"


def _conn(tmp_path, name="q.db"):
    conn = db.connect(tmp_path / name)
    db.migrate(conn)
    conn.execute(
        "INSERT INTO users (name, email, password_hash, role) "
        "VALUES ('Op', 'op@e.com', 'x', 'admin')"
    )
    conn.commit()
    return conn


def _issue(conn, title, *, project_id=None, status="open"):
    made = issues.create_issue(
        conn, title=title, body="", created_by=1, project_id=project_id, commit=True
    )
    if status != "open":
        issues.update_issue(conn, made["id"], status=status, commit=True)
    return made["id"]


def _admin(client):
    client.post(
        "/users", json={"email": "a@e.com", "name": "Ann", "password": PASSWORD}
    )


def _login(client, email="a@e.com"):
    client.post("/login", data={"email": email, "password": PASSWORD})
    return client


# ---------------------------------------------------------------------------
# Q-2 — rollups: the numbers, and the bug that made them lie.
# ---------------------------------------------------------------------------


def test_backlog_children_are_bucketed_individually(tmp_path):
    """The regression test for the GROUP BY alias collision. Backlog children
    have NO project_statuses rows, so the joined category column is NULL for
    every one of them — grouping on that column instead of the resolved
    expression silently merged them into a single bucket."""
    conn = _conn(tmp_path)
    parent = _issue(conn, "epic")
    _issue(conn, "shipped", status="done")
    _issue(conn, "underway", status="in_progress")
    _issue(conn, "waiting")
    for child in (2, 3, 4):
        issues.set_parent(conn, child, parent, commit=True)
    conn.commit()

    rolled = rollups.child_rollup(conn, parent)
    assert rolled["counts"] == {"todo": 1, "doing": 1, "done": 1}
    assert rolled["total"] == 3
    assert rolled["done"] == 1
    assert rolled["percent_done"] == 33


def test_done_ness_follows_the_project_category_not_the_status_name(tmp_path):
    """A project whose finished state is called `shipped` must roll up exactly
    like one that calls it `done` — the promise QUERY.md and WORKFLOW_GATES.md
    already make about closed-ness."""
    conn = _conn(tmp_path)
    from athena.aegis import statuses

    pid = projects.create_project(conn, key="ATH", name="A", created_by=1, commit=True)[
        "id"
    ]
    statuses.add_status(conn, pid, "shipped", "done", commit=True)
    conn.commit()
    parent = _issue(conn, "epic", project_id=pid)
    child = _issue(conn, "custom done", project_id=pid)
    issues.update_issue(conn, child, status="shipped", commit=True)
    issues.set_parent(conn, child, parent, commit=True)
    conn.commit()

    rolled = rollups.child_rollup(conn, parent)
    assert rolled["counts"]["done"] == 1
    assert rolled["percent_done"] == 100


def test_archived_children_are_excluded_and_said_out_loud(tmp_path):
    """Abandoned work must not sit in a denominator forever, but a bar that
    quietly drops rows is the same lie an unlabelled partial picture would be."""
    conn = _conn(tmp_path)
    parent = _issue(conn, "epic")
    live = _issue(conn, "live")
    gone = _issue(conn, "abandoned")
    issues.set_parent(conn, live, parent, commit=True)
    issues.set_parent(conn, gone, parent, commit=True)
    conn.execute(
        "UPDATE issues SET archived_at = datetime('now') WHERE id = ?", (gone,)
    )
    conn.commit()

    rolled = rollups.child_rollup(conn, parent)
    assert rolled["total"] == 1
    assert rolled["archived_excluded"] == 1
    assert rolled["has_children"] is True


def test_percent_reserves_the_ends_for_the_truth(tmp_path):
    """100% must mean everything is done and 0% must mean nothing is — plain
    rounding would call 199 of 200 children a finished job."""
    conn = _conn(tmp_path)
    parent = _issue(conn, "epic")
    children = [_issue(conn, f"child {index}") for index in range(200)]
    for child in children:
        issues.set_parent(conn, child, parent, commit=True)
    for child in children[:199]:
        issues.update_issue(conn, child, status="done", commit=True)
    conn.commit()

    nearly = rollups.child_rollup(conn, parent)
    assert nearly["done"] == 199 and nearly["total"] == 200
    assert nearly["percent_done"] == 99

    issues.update_issue(conn, children[199], status="done", commit=True)
    conn.commit()
    assert rollups.child_rollup(conn, parent)["percent_done"] == 100


def test_a_parent_whose_children_are_all_archived_says_so(tmp_path):
    """Reporting 0% would read as untouched work; there is work, and all of it
    was set aside."""
    conn = _conn(tmp_path)
    parent = _issue(conn, "epic")
    child = _issue(conn, "abandoned")
    issues.set_parent(conn, child, parent, commit=True)
    conn.execute(
        "UPDATE issues SET archived_at = datetime('now') WHERE id = ?", (child,)
    )
    conn.commit()

    rolled = rollups.child_rollup(conn, parent)
    assert rolled["total"] == 0
    assert rolled["archived_excluded"] == 1
    assert rolled["has_children"] is True
    assert rolled["segments"] == []


def test_segment_widths_are_computed_once_for_both_surfaces(tmp_path):
    conn = _conn(tmp_path)
    parent = _issue(conn, "epic")
    for index, status in enumerate(("done", "in_progress", "open", "open")):
        child = _issue(conn, f"child {index}", status=status)
        issues.set_parent(conn, child, parent, commit=True)
    conn.commit()

    rolled = rollups.child_rollup(conn, parent)
    segments = rolled["segments"]
    assert [segment["bucket"] for segment in segments] == ["done", "doing", "todo"]
    assert [segment["count"] for segment in segments] == [1, 1, 2]
    assert sum(segment["percent"] for segment in segments) == pytest.approx(100)
    # The bar's buckets DERIVE from the one vocabulary (finished-first), never
    # a second literal tuple: a category added to statuses.CATEGORIES must
    # appear in the bar the same day it appears in the counts, or the bar
    # quietly sums below 100% (review finding).
    assert [segment["bucket"] for segment in segments] == [
        bucket for bucket in reversed(rollups.BUCKETS) if rolled["counts"][bucket]
    ]


def test_a_parent_with_no_children_reports_no_progress(tmp_path):
    """Zero children is not "finished" — 0% with no bar, never 100%."""
    conn = _conn(tmp_path)
    lonely = _issue(conn, "no kids")
    conn.commit()
    rolled = rollups.child_rollup(conn, lonely)
    assert rolled == {
        "counts": {"todo": 0, "doing": 0, "done": 0},
        "segments": [],
        "total": 0,
        "done": 0,
        "percent_done": 0,
        "archived_excluded": 0,
        "has_children": False,
    }


def test_rollup_counts_only_children_the_viewer_can_see(tmp_path):
    """A child may live in a private project under a visible parent. Counting it
    would turn the progress bar into an existence oracle for that work."""
    conn = _conn(tmp_path)
    private = projects.create_project(
        conn, key="SEC", name="Secret", created_by=1, commit=True
    )["id"]
    conn.execute("UPDATE projects SET visibility = 'private' WHERE id = ?", (private,))
    parent = _issue(conn, "epic")
    hidden = _issue(conn, "hidden child", project_id=private, status="done")
    open_child = _issue(conn, "open child")
    issues.set_parent(conn, hidden, parent, commit=True)
    issues.set_parent(conn, open_child, parent, commit=True)
    conn.commit()

    everything = rollups.child_rollup(conn, parent)
    assert everything["total"] == 2

    outsider = rollups.child_rollup(conn, parent, visible_project_ids=set())
    assert outsider["total"] == 1
    assert outsider["counts"]["done"] == 0
    # The hidden child is absent from the count and NOT reported as excluded:
    # naming it would be the leak this gate exists to prevent.
    assert outsider["archived_excluded"] == 0


# ---------------------------------------------------------------------------
# The surfaces: web, REST, MCP, and the embed.
# ---------------------------------------------------------------------------


def test_issue_page_shows_a_live_progress_bar(tmp_path):
    with TestClient(create_app(tmp_path / "bar.db")) as client:
        _admin(client)
        _login(client)
        parent = client.post("/issues", json={"title": "epic"}, headers=H1).json()
        first = client.post("/issues", json={"title": "one"}, headers=H1).json()
        second = client.post("/issues", json={"title": "two"}, headers=H1).json()
        for child in (first, second):
            client.put(
                f"/issues/{child['id']}/parent",
                json={"parent_id": parent["id"]},
                headers=H1,
            )
        client.patch(f"/issues/{first['id']}", json={"status": "done"}, headers=H1)

        page = client.get(f"/aegis/issues/{parent['id']}").text
        assert "(1/2 done)" in page
        assert "rollup-bar" in page
        assert "50% done" in page

        # Live: closing the second child moves the bar with no stored column.
        client.patch(f"/issues/{second['id']}", json={"status": "done"}, headers=H1)
        assert "100% done" in client.get(f"/aegis/issues/{parent['id']}").text


def test_rollup_embed_resolves_through_the_same_computation(tmp_path):
    with TestClient(create_app(tmp_path / "embed.db")) as client:
        _admin(client)
        parent = client.post("/issues", json={"title": "epic"}, headers=H1).json()
        child = client.post("/issues", json={"title": "one"}, headers=H1).json()
        client.put(
            f"/issues/{child['id']}/parent",
            json={"parent_id": parent["id"]},
            headers=H1,
        )

        resolved = client.post(
            "/embeds/resolve",
            json={"text": f"```athena\nkind: rollup\nissue: {parent['id']}\n```"},
            headers=H1,
        ).json()[0]
        assert resolved["kind"] == "rollup"
        assert resolved["error"] is None
        assert resolved["rollup"]["total"] == 1
        assert resolved["item"]["id"] == parent["id"]

        # The vocabulary is emitted, not restated, so help learns the kind free.
        assert "rollup" in client.get("/embeds/help", headers=H1).json()["kinds"]


@pytest.mark.parametrize(
    ("directive", "fragment"),
    [
        ("kind: rollup", "needs an 'issue:'"),
        ("kind: rollup\nissue: 1\nq: is:open", "takes an 'issue:'"),
        ("kind: rollup\nissue: 99999", "no issue matches"),
        ("kind: count\nissue: 1", "'kind: issue' or 'kind: rollup'"),
    ],
)
def test_rollup_directive_refusals_name_the_problem(tmp_path, directive, fragment):
    """A refused embed renders a message naming what was wrong — never a blank
    space that reads as "nothing to show"."""
    with TestClient(create_app(tmp_path / "refuse.db")) as client:
        _admin(client)
        client.post("/issues", json={"title": "an issue"}, headers=H1)
        resolved = client.post(
            "/embeds/resolve",
            json={"text": f"```athena\n{directive}\n```"},
            headers=H1,
        ).json()[0]
        assert fragment in resolved["error"]


def test_rollup_embed_counts_only_what_the_reader_may_see(tmp_path):
    """Two readers, one directive, different numbers — the embed resolves per
    request against the viewer, and a private child never reaches an outsider."""
    app = create_app(tmp_path / "embedvis.db")
    with TestClient(app) as owner:
        _admin(owner)
        _login(owner)
        private = owner.post(
            "/projects", json={"key": "SEC", "name": "Secret"}, headers=H1
        ).json()
        owner.put(
            f"/projects/{private['id']}/visibility",
            json={"visibility": "private"},
            headers=H1,
        )
        parent = owner.post("/issues", json={"title": "epic"}, headers=H1).json()
        hidden = owner.post(
            "/issues",
            json={"title": "classified", "project_id": private["id"]},
            headers=H1,
        ).json()
        plain = owner.post("/issues", json={"title": "open"}, headers=H1).json()
        for child in (hidden, plain):
            owner.put(
                f"/issues/{child['id']}/parent",
                json={"parent_id": parent["id"]},
                headers=H1,
            )

        text = f"```athena\nkind: rollup\nissue: {parent['id']}\n```"
        mine = owner.post("/embeds/resolve", json={"text": text}, headers=H1).json()[0]
        assert mine["rollup"]["total"] == 2

        anonymous = TestClient(app)
        theirs = anonymous.post("/embeds/resolve", json={"text": text}).json()[0]
        assert theirs["rollup"]["total"] == 1
