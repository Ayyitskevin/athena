"""Nothing an agent reads changes when only work hidden from it changes.

The independent review found hidden work showing through aggregates: whether
a parent waited on its owner, the work query's has: atoms, the moment and count
of a notice. Each was fixed where it was found. This test looks for the class
instead of the instances: an agent's every read, taken before and after the
operator changes only work in a private project the agent is not in, must be
the same.

The reads are every GET operation of the agent API (the routes an agent's
bearer token can call, from agent_openapi's own inventory) whose path
parameters this workspace can fill with visible ids, plus the query forms an
agent uses most (work queries, counts, full-text search, the event feed). The clock is held
still, so a difference is a disclosure, not time passing.

One disclosure is by design and is kept out of the hidden changes: an issue
blocked by a hidden issue is not ready (one you cannot see still blocks, as
QUERY.md and DESK.md say). Adding or closing a hidden blocker of a visible
issue therefore changes what is ready, and is not among the changes below.
"""

from __future__ import annotations

from itertools import product
import re
from typing import Any

from fastapi.testclient import TestClient

from athena import agent_openapi, config
from athena.main import AGENT_TRANSPORT
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff"
    b"\xff?\x00\x05\xfe\x02\xfe\xa75\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82"
)

#: Words in hidden titles and bodies, searched for by the agent.
HIDDEN_WORDS = ("Kestrel", "Osprey", "Merlin")

QUERIES = (
    "",
    "is:open",
    "is:closed",
    "is:ready",
    "is:claimed",
    "is:unassigned",
    "has:children",
    "-has:children",
    "has:parent",
    "-has:parent",
    "has:blockers",
    "has:labels",
    "assignee:@me",
    "project:none",
    "project:PUB",
    "sort:idle-desc",
    "sort:priority-desc",
    "Kestrel",
)


class Workspace:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        bootstrap(client)
        self.sol = onboard_agent(client)
        self.agent = bearer(self.sol)
        sol_id = self.sol["user"]["id"]
        self.public = self._project("PUB", "Public work")
        self.secret = self._project("SEC", "Secret work", private=True)

        # Visible work, with hidden work beside, above and below it.
        self.parent = self.issue("Outcome", project_id=self.public, assignee_id=sol_id)
        self.child = self.issue(
            "Visible slice",
            project_id=self.public,
            parent_id=self.parent,
            assignee_id=sol_id,
        )
        self.hidden_child = self.issue(
            "Kestrel slice", project_id=self.secret, parent_id=self.parent
        )
        self.hidden_blocker = self.issue("Osprey blocker", project_id=self.secret)
        self.blocked = self.issue(
            "Blocked visibly", project_id=self.public, assignee_id=sol_id
        )
        self.link(self.hidden_blocker, self.blocked, "blocks")
        self.hidden_parent = self.issue("Merlin outcome", project_id=self.secret)
        self.orphan = self.issue(
            "Slice of hidden work", parent_id=self.hidden_parent, assignee_id=sol_id
        )
        self.backlog = self.issue("Backlog chore", body="Plain words.")
        comment = client.post(
            f"/issues/{self.child}/comments",
            json={"body": f"Start with #{self.parent}."},
            headers=ADMIN,
        )
        assert comment.status_code == 201, comment.text
        self.comment = comment.json()["id"]
        stored = client.post(
            f"/issues/{self.child}/attachments",
            files={"file": ("plan.png", PNG, "image/png")},
            headers=ADMIN,
        )
        assert stored.status_code == 201, stored.text
        self.attachment = stored.json()["id"]
        space = client.post(
            "/spaces", json={"key": "DOC", "name": "Handbook"}, headers=ADMIN
        )
        assert space.status_code == 201, space.text
        self.space = space.json()["id"]
        page = client.post(
            f"/spaces/{self.space}/pages",
            json={"title": "Runbook", "body": f"Outcome is #{self.parent}."},
            headers=ADMIN,
        )
        assert page.status_code == 201, page.text
        self.page = page.json()["id"]
        hidden_space = client.post(
            "/spaces", json={"key": "PRV", "name": "Private notes"}, headers=ADMIN
        )
        assert hidden_space.status_code == 201, hidden_space.text
        self.hidden_space = hidden_space.json()["id"]
        closed = client.put(
            f"/spaces/{self.hidden_space}/visibility",
            json={"visibility": "private"},
            headers=ADMIN,
        )
        assert closed.status_code == 200, closed.text
        self.visible = [
            self.parent,
            self.child,
            self.blocked,
            self.orphan,
            self.backlog,
        ]

    def _project(self, key: str, name: str, *, private: bool = False) -> int:
        made = self.client.post(
            "/projects", json={"key": key, "name": name}, headers=ADMIN
        )
        assert made.status_code == 201, made.text
        project = made.json()["id"]
        if private:
            hidden = self.client.put(
                f"/projects/{project}/visibility",
                json={"visibility": "private"},
                headers=ADMIN,
            )
            assert hidden.status_code == 200, hidden.text
        return project

    def issue(self, title: str, **fields: Any) -> int:
        made = self.client.post(
            "/issues", json={"title": title, **fields}, headers=ADMIN
        )
        assert made.status_code == 201, made.text
        return made.json()["id"]

    def link(self, source: int, target: int, relation: str) -> None:
        linked = self.client.post(
            f"/issues/{source}/links",
            json={"target_ref": str(target), "relation": relation},
            headers=ADMIN,
        )
        assert linked.status_code == 201, linked.text

    def edit(self, issue_id: int, **fields: Any) -> None:
        tag = self.client.get(f"/issues/{issue_id}", headers=ADMIN).headers["ETag"]
        done = self.client.patch(
            f"/issues/{issue_id}", json=fields, headers={**ADMIN, "If-Match": tag}
        )
        assert done.status_code == 200, done.text

    def change_only_hidden_work(self) -> None:
        """Everything here writes only to the private project and the private
        space: new hidden children under visible issues, hidden edits, links
        and mentions from hidden work to visible work, a hidden attachment."""
        self.issue(
            "Kestrel second slice", project_id=self.secret, parent_id=self.parent
        )
        self.issue("Kestrel grandchild", project_id=self.secret, parent_id=self.child)
        self.edit(self.hidden_child, status="done")
        self.edit(
            self.hidden_parent, title="Merlin outcome, renamed", priority="urgent"
        )
        self.edit(self.hidden_blocker, body="Osprey details, edited.")
        another = self.issue("Kestrel blocker of hidden work", project_id=self.secret)
        self.link(another, self.hidden_child, "blocks")
        self.link(another, self.orphan, "relates")
        mention = self.client.post(
            f"/issues/{self.hidden_parent}/comments",
            json={"body": f"Merlin notes: see #{self.orphan} and #{self.parent}."},
            headers=ADMIN,
        )
        assert mention.status_code == 201, mention.text
        page = self.client.post(
            f"/spaces/{self.hidden_space}/pages",
            json={
                "title": "Merlin plan",
                "body": f"Kestrel notes on #{self.parent} and [[page:{self.page}]].",
            },
            headers=ADMIN,
        )
        assert page.status_code == 201, page.text
        edited = self.client.patch(
            f"/pages/{page.json()['id']}",
            json={"body": f"Osprey rewrite naming #{self.orphan}."},
            headers=ADMIN,
        )
        assert edited.status_code == 200, edited.text
        stored = self.client.post(
            f"/issues/{self.hidden_parent}/attachments",
            files={"file": ("merlin.png", PNG, "image/png")},
            headers=ADMIN,
        )
        assert stored.status_code == 201, stored.text


_PARAM = re.compile(r"{([^}:]+)(?::[^}]+)?}")


def _reads(app, ws: Workspace) -> list[str]:
    """Every agent GET path this workspace can fill with visible ids."""
    visible = [str(i) for i in ws.visible]
    fill = {
        "issue_id": visible,
        "ref": visible,
        "target_id": visible,
        "target_kind": ["issue"],
        "project_id": [str(ws.public)],
        "user_id": [str(ws.sol["user"]["id"])],
        "comment_id": [str(ws.comment)],
        "attachment_id": [str(ws.attachment)],
        "space_id": [str(ws.space)],
        "page_id": [str(ws.page)],
    }
    paths: set[str] = set()
    for route, kind in agent_openapi.classified_routes(app, AGENT_TRANSPORT):
        if kind != agent_openapi.AGENT or "GET" not in (route.methods or ()):
            continue
        template = route.path_format
        names = list(dict.fromkeys(_PARAM.findall(template)))
        if any(name not in fill for name in names):
            continue
        for values in product(*(fill[name] for name in names)):
            path = template
            for name, value in zip(names, values, strict=True):
                path = re.sub(r"{%s(?::[^}]+)?}" % name, value, path)
            paths.add(path)
    for query in QUERIES:
        paths.add(f"/issues?q={query}&limit=100")
        paths.add(f"/issues/query/count?q={query}")
    for word in (*HIDDEN_WORDS, "slice", "Outcome"):
        paths.add(f"/search?q={word}")
        paths.add(f"/search/workspace?q={word}")
        paths.add(f"/issues/search?q={word}")
    paths.add("/events?after=0&limit=200")
    paths.add("/activity?limit=200")
    return sorted(paths)


def _snapshot(client: TestClient, paths: list[str], headers) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for path in paths:
        answer = client.get(path, headers=headers, follow_redirects=False)
        kind = answer.headers.get("content-type", "")
        body: Any = answer.json() if "json" in kind else answer.text
        seen[path] = (answer.status_code, body)
    return seen


def _differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    return [path for path in before if before[path] != after[path]]


def test_hidden_only_changes_change_nothing_an_agent_reads(
    tmp_path, monkeypatch, clock
):
    attach = tmp_path / "attach"
    attach.mkdir()
    monkeypatch.setattr(config, "ATTACH_DIR", str(attach))
    # Three passes of every read: far over a token's per-minute allowance, and
    # a refusal in one pass and not the other would read as a difference.
    monkeypatch.setattr(config, "TOKEN_RATE_LIMIT_PER_MINUTE", 0)
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        ws = Workspace(client)
        paths = _reads(app, ws)
        assert len(paths) > 100, len(paths)
        # What the operator, who sees everything, reads of the same work.
        operator_paths = [f"/issues/{ws.parent}/children", "/issues?q=Kestrel"]
        operator_before = _snapshot(client, operator_paths, ADMIN)

        # Reading may itself settle state (a cursor, a last-seen mark): read
        # until two passes agree, so the comparison starts from rest.
        first = _snapshot(client, paths, ws.agent)
        settled = _snapshot(client, paths, ws.agent)
        assert _differences(first, settled) == [], "reads are not repeatable"

        ws.change_only_hidden_work()
        after = _snapshot(client, paths, ws.agent)
        changed = _differences(settled, after)
        assert changed == [], {
            path: {"before": settled[path], "after": after[path]} for path in changed
        }

        # The operator does see the change: the reads are not simply blind to
        # what was done.
        operator_after = _snapshot(client, operator_paths, ADMIN)
        assert _differences(operator_before, operator_after) == operator_paths
