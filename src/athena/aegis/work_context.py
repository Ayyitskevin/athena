"""Bounded, visibility-safe issue context for an operator or delegated agent.

The projection intentionally describes only the request actor's current visible
snapshot.  It is useful context for deciding what to do, but it is not a claim,
lease, readiness check, liveness signal, or replay contract.
"""

from __future__ import annotations

from collections.abc import Callable
import copy
import sqlite3
from typing import Any

from athena.aegis import (
    claim_handoffs,
    completion_evidence,
    definition_of_done,
    forge,
    issue_activity,
    issue_etags,
    issues,
    lease_commands,
    leases,
    related_learnings,
    review_queue,
    ready_queue,
    review_request_projection,
    statuses,
    work_order,
)
from athena.core import (
    access,
    activity,
    authorship,
    db,
    etag,
    fleet_roster,
    graph,
    links,
    packet_time,
    runbook_hints,
)


SCHEMA = "athena.issue_work_context.v1"
SCOPE = "visible_to_request_actor"
#: Where readiness IS asserted, since this packet does not assert it.
READINESS_POINTER = (
    "this packet does not assert ready or unblocked; the desk's work.ready lane "
    "(GET /desk/ready) does, for you: visible, to-do or doing, no live lease, no "
    "blocker that is not done, and claimable by you, bounded with its own total"
)

#: The packet's fixed explanations, identical on every read. The answer
#: glossary (aegis/answer_glossary.py) serves them once and a lean packet
#: omits them (AD2, D29).
SEMANTICS = {
    "snapshot": "current_visible_state",
    "does_not_assert": [
        "claimed",
        "ready",
        "unblocked",
        "running",
        "live",
        "replay_safe",
    ],
    # This packet still asserts none of that. The read that does assert
    # readiness, by a stated rule and with its own bound, is the ready lane.
    "readiness": READINESS_POINTER,
}
PROTOCOL = {
    "claim_one_issue": True,
    "do_not_touch_other_work": True,
    "complete_does_not_close_issue": True,
}
CLAIMANT_POLICY = (
    "assignee, delegated contributor, or admin; creator alone is insufficient"
)
CLAIMANT_MEANING = (
    "claimant policy snapshot, not authority or full claim eligibility; "
    "write-time scope, visibility, ETag, generation and conflict checks still apply"
)
#: ``how_to_claim`` beside its per-reader ``claimant_prerequisite``.
HOW_TO_CLAIM = {
    "header": "If-Match",
    "from": "issue_etag",
    "not": "the work-context packet's own tag (work_context_etag over MCP)",
    "paths": (
        "optional relative POSIX files; omitted/null retains on renewal, "
        "[] means issue-only"
    ),
    "coordination_root": (
        "with a catalog: a reviewed selector from the operator; "
        "not authority or location proof"
    ),
    "path_fence": (
        "rooted: a catalog root; lexical, root unknown: no catalog, compared "
        "as written; unresolved: separation unproven; issue_only: none"
    ),
}

GENERAL_LIMIT = 20
REFERENCE_LIMIT = 10
ACTIVITY_LIMIT = 30
ISSUE_DESCRIPTION_LIMIT = 50_000
PAGE_BODY_LIMIT = 8_000
COMMENT_BODY_LIMIT = 4_000
ACTIVITY_DETAIL_LIMIT = 1_000

_RELATED_COLUMNS = (
    "i.id, i.title, i.status, i.priority, i.project_id, i.project_seq, "
    "i.archived_at, p.name AS project_name, p.key AS project_key"
)
_RELATED_FROM = "issues i LEFT JOIN projects p ON p.id = i.project_id"


def context_etag(payload: dict[str, Any]) -> str:
    """Return the strong validator for exactly one work-context payload."""
    return etag.strong_etag("issue-work-context-v1", payload)


def agent_packet(payload: dict[str, Any]) -> dict[str, Any]:
    """The payload as an agent receives it: every timestamp in the one shape
    (A13, ``core/packet_time.py``). REST and ready pickup hash THIS, so the
    context tag they report is one value. It holds no expiry, so no clock enters
    it and the tag stays a function of state; the browser preview renders the
    payload itself."""
    return packet_time.stamp(payload, now=packet_time.clock())


def _excerpt(value: str | None, limit: int) -> dict[str, Any]:
    text = value or ""
    total_chars = len(text)
    return {
        "text": text[:limit],
        "total_chars": total_chars,
        "truncated": total_chars > limit,
    }


def _visibility_clause(
    alias: str, visible_ids: set[int] | None, container_column: str
) -> tuple[str, list[int]]:
    if visible_ids is None:
        return "1 = 1", []
    if not visible_ids:
        if container_column == "project_id":
            return f"{alias}.{container_column} IS NULL", []
        return "0 = 1", []
    placeholders = ",".join("?" for _ in visible_ids)
    values = sorted(visible_ids)
    if container_column == "project_id":
        return (
            f"({alias}.{container_column} IS NULL OR "
            f"{alias}.{container_column} IN ({placeholders}))",
            values,
        )
    return f"{alias}.{container_column} IN ({placeholders})", values


def _bounded_group(
    conn: sqlite3.Connection,
    *,
    select_sql: str,
    params: list[Any],
    order_by: str,
    limit: int,
    mapper: Callable[[sqlite3.Row], dict[str, Any]],
) -> dict[str, Any]:
    total = conn.execute(
        f"SELECT COUNT(*) AS n FROM ({select_sql}) AS visible_rows", params
    ).fetchone()["n"]
    rows = conn.execute(
        f"{select_sql} ORDER BY {order_by} LIMIT ?", [*params, limit]
    ).fetchall()
    return {
        "items": [mapper(row) for row in rows],
        "visible_total": total,
        "clipped": total > len(rows),
    }


def _issue_key(row: sqlite3.Row | dict[str, Any]) -> str | None:
    key = row["project_key"]
    seq = row["project_seq"]
    return f"{key}-{seq}" if key and seq is not None else None


def _related_issue(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "key": _issue_key(row),
        "title": row["title"],
        "status": row["status"],
        "status_category": None,
        "priority": row["priority"],
        "project_id": row["project_id"],
        "project_name": row["project_name"],
        "archived_at": row["archived_at"],
    }


def _with_status_category(
    conn: sqlite3.Connection, item: dict[str, Any]
) -> dict[str, Any]:
    item["status_category"] = statuses.category_of(
        conn, item["project_id"], item["status"]
    )
    return item


def _related_from_issue(conn: sqlite3.Connection, issue: dict) -> dict[str, Any]:
    item = {
        "id": issue["id"],
        "key": issue["key"],
        "title": issue["title"],
        "status": issue["status"],
        "status_category": None,
        "priority": issue["priority"],
        "project_id": issue["project_id"],
        "project_name": issue["project_name"],
        "archived_at": issue["archived_at"],
    }
    return _with_status_category(conn, item)


def _related_group(
    conn: sqlite3.Connection,
    *,
    from_sql: str,
    where_sql: str,
    params: list[Any],
    visible_project_ids: set[int] | None,
    limit: int = GENERAL_LIMIT,
) -> dict[str, Any]:
    gate, gate_params = _visibility_clause("i", visible_project_ids, "project_id")
    select_sql = (
        f"SELECT {_RELATED_COLUMNS} FROM {from_sql} WHERE ({where_sql}) AND ({gate})"
    )
    return _bounded_group(
        conn,
        select_sql=select_sql,
        params=[*params, *gate_params],
        order_by="i.id",
        limit=limit,
        mapper=lambda row: _with_status_category(conn, _related_issue(row)),
    )


#: How far up a slice looks for the work order it inherits, and how much of
#: each inherited part it shows (AD7).
MAX_INHERIT_DEPTH = 5
INHERITED_PART_LIMIT = 1000


def _inherited_work_order(
    conn: sqlite3.Connection, issue: dict, actor: dict | None, own: dict
) -> dict[str, Any] | None:
    """The work order a slice inherits (AD7): from the nearest ancestor the
    reader can see whose body has any of the six parts, when the issue's own
    body lacks at least one. ``parts`` holds the text of the parts the issue
    lacks and the ancestor has; the issue's own parts still win. ``None``
    when there is nothing to inherit."""
    if not own["missing"]:
        return None
    seen = {issue["id"]}
    parent_id = issue.get("parent_id")
    for _ in range(MAX_INHERIT_DEPTH):
        if not parent_id or parent_id in seen:
            return None
        seen.add(parent_id)
        if not access.can_see_issue(conn, actor, parent_id):
            return None
        ancestor = issues.get_issue(conn, parent_id)
        if ancestor is None:
            return None
        texts = work_order.sections(ancestor["body"])
        if texts:
            parts = {
                part: _excerpt(text, INHERITED_PART_LIMIT)
                for part, text in texts.items()
                if part in own["missing"]
            }
            if not parts:
                return None
            authors = issue_activity.issue_text_authors(
                conn, [ancestor["id"]], actor=actor
            )
            return {
                "from": {"id": ancestor["id"], "key": ancestor["key"]},
                "present": list(texts),
                "parts": parts,
                "authored_by": authors[ancestor["id"]],
            }
        parent_id = ancestor.get("parent_id")
    return None


def _hierarchy(
    conn: sqlite3.Connection,
    issue: dict,
    actor: dict | None,
    visible_project_ids: set[int] | None,
) -> dict[str, Any]:
    parent = None
    if issue.get("parent_id") and access.can_see_issue(conn, actor, issue["parent_id"]):
        parent_issue = issues.get_issue(conn, issue["parent_id"])
        if parent_issue is not None:
            parent = _related_from_issue(conn, parent_issue)
    children = _related_group(
        conn,
        from_sql=_RELATED_FROM,
        where_sql="i.parent_id = ?",
        params=[issue["id"]],
        visible_project_ids=visible_project_ids,
    )
    return {"parent": parent, "children": children}


def _dependencies(
    conn: sqlite3.Connection,
    issue_id: int,
    visible_project_ids: set[int] | None,
    actor: dict | None,
) -> dict[str, Any]:
    blocks = _related_group(
        conn,
        from_sql=(
            "issue_links l JOIN issues i ON i.id = l.to_id "
            "LEFT JOIN projects p ON p.id = i.project_id"
        ),
        where_sql="l.from_id = ? AND l.kind = 'blocks'",
        params=[issue_id],
        visible_project_ids=visible_project_ids,
    )
    # What waits on this work says what it needs of it (P5): each issue this
    # one blocks that is not done carries the opening of its body, as a ready
    # item does, so whoever builds this issue reads what will be built on it.
    # In the measured runs `delete` was built as a marker line left in the
    # entries file in 7 of 21 Athena runs and in none of 8 folder runs; the
    # issue built on it says "the rewrite of the entries file that TALLY-3
    # introduces", which every folder agent read and an Athena seat saw only
    # as the title "Edit an entry". The rows are the group's own, which the
    # visibility gate above already limited to what the actor may see.
    waiting = [
        int(item["id"])
        for item in blocks["items"]
        if item.get("status_category") != "done"
    ]
    found = ready_queue.openings(conn, waiting, actor=actor)
    for item in blocks["items"]:
        if int(item["id"]) in found:
            item["opening"] = found[int(item["id"])]
    blocked_by = _related_group(
        conn,
        from_sql=(
            "issue_links l JOIN issues i ON i.id = l.from_id "
            "LEFT JOIN projects p ON p.id = i.project_id"
        ),
        where_sql="l.to_id = ? AND l.kind = 'blocks'",
        params=[issue_id],
        visible_project_ids=visible_project_ids,
    )
    relates = _related_group(
        conn,
        from_sql=(
            "issue_links l JOIN issues i ON i.id = "
            "CASE WHEN l.from_id = ? THEN l.to_id ELSE l.from_id END "
            "LEFT JOIN projects p ON p.id = i.project_id"
        ),
        where_sql="l.kind = 'relates' AND (l.from_id = ? OR l.to_id = ?)",
        params=[issue_id, issue_id, issue_id],
        visible_project_ids=visible_project_ids,
    )
    # Match statuses.category_of: backlog (and the defensive no-status-row project
    # fallback) uses the built-in lifecycle; a known custom status uses its category;
    # an unknown status is conservatively treated as open, never as resolved.
    not_done = (
        "COALESCE((SELECT ps.category FROM project_statuses ps "
        "WHERE ps.project_id = i.project_id AND ps.name = i.status LIMIT 1), "
        "CASE WHEN i.project_id IS NULL OR NOT EXISTS ("
        "SELECT 1 FROM project_statuses any_ps "
        "WHERE any_ps.project_id = i.project_id) THEN CASE i.status "
        "WHEN 'open' THEN 'todo' WHEN 'in_progress' THEN 'doing' "
        "WHEN 'done' THEN 'done' END END) IS NOT 'done'"
    )
    open_blockers = _related_group(
        conn,
        from_sql=(
            "issue_links l JOIN issues i ON i.id = l.from_id "
            "LEFT JOIN projects p ON p.id = i.project_id"
        ),
        where_sql=f"l.to_id = ? AND l.kind = 'blocks' AND ({not_done})",
        params=[issue_id],
        visible_project_ids=visible_project_ids,
    )
    return {
        "open_blockers": open_blockers,
        "blocked_by": blocked_by,
        "blocks": blocks,
        "relates": relates,
    }


def _contributors(conn: sqlite3.Connection, issue_id: int) -> dict[str, Any]:
    select_sql = (
        "SELECT ic.user_id, u.name, u.is_agent, ic.added_by, ic.added_at "
        "FROM issue_contributors ic JOIN users u ON u.id = ic.user_id "
        "WHERE ic.issue_id = ?"
    )
    return _bounded_group(
        conn,
        select_sql=select_sql,
        params=[issue_id],
        order_by="u.name COLLATE NOCASE, ic.user_id",
        limit=GENERAL_LIMIT,
        mapper=lambda row: {
            "user_id": row["user_id"],
            "name": row["name"],
            "is_agent": bool(row["is_agent"]),
            "added_by": row["added_by"],
            "added_at": row["added_at"],
        },
    )


def _attachments(conn: sqlite3.Connection, issue_id: int) -> dict[str, Any]:
    select_sql = (
        "SELECT id, filename, content_type, byte_size, sha256, uploaded_by, "
        "created_at FROM attachments "
        "WHERE target_kind = 'issue' AND target_id = ?"
    )
    return _bounded_group(
        conn,
        select_sql=select_sql,
        params=[issue_id],
        order_by="id",
        limit=GENERAL_LIMIT,
        mapper=lambda row: dict(row),
    )


def _comments(conn: sqlite3.Connection, issue_id: int) -> dict[str, Any]:
    select_sql = (
        "SELECT c.id, c.author_id, u.name AS author_name, c.body, c.created_at, "
        "c.imported_at "
        "FROM comments c JOIN users u ON u.id = c.author_id "
        "WHERE c.issue_id = ?"
    )
    total = conn.execute(
        f"SELECT COUNT(*) AS n FROM ({select_sql}) AS visible_rows", [issue_id]
    ).fetchone()["n"]
    # Keep the newest bounded window, then present that window chronologically.
    rows = conn.execute(
        f"SELECT * FROM ({select_sql} ORDER BY c.id DESC LIMIT ?) recent ORDER BY id",
        (issue_id, GENERAL_LIMIT),
    ).fetchall()
    return {
        "items": [
            {
                "id": row["id"],
                "author_id": row["author_id"],
                "author_name": row["author_name"],
                "body": _excerpt(row["body"], COMMENT_BODY_LIMIT),
                "created_at": row["created_at"],
                # Read by _mark_authors and removed there (G3).
                "imported_at": row["imported_at"],
            }
            for row in rows
        ],
        "visible_total": total,
        "clipped": total > len(rows),
    }


def _outgoing_references(
    conn: sqlite3.Connection,
    issue_id: int,
    visible_project_ids: set[int] | None,
    visible_space_ids: set[int] | None,
) -> dict[str, Any]:
    issue_gate, issue_gate_params = _visibility_clause(
        "i", visible_project_ids, "project_id"
    )
    page_gate, page_gate_params = _visibility_clause(
        "pg", visible_space_ids, "space_id"
    )
    select_sql = (
        "SELECT 'issue' AS kind, i.id AS id, i.title, p.key AS project_key, "
        "i.project_seq, i.status, i.priority, i.project_id, "
        "p.name AS project_name, i.archived_at, NULL AS space_id, "
        "NULL AS space_key, NULL AS space_name, NULL AS page_body "
        "FROM links l JOIN issues i ON i.id = l.target_id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "WHERE l.source_kind = 'issue' AND l.source_id = ? "
        "AND l.target_kind = 'issue' AND (" + issue_gate + ") "
        "UNION ALL "
        "SELECT 'page' AS kind, pg.id AS id, pg.title, NULL AS project_key, "
        "NULL AS project_seq, NULL AS status, NULL AS priority, "
        "NULL AS project_id, NULL AS project_name, NULL AS archived_at, "
        "pg.space_id, s.key AS space_key, s.name AS space_name, "
        "pg.body AS page_body "
        "FROM links l JOIN pages pg ON pg.id = l.target_id "
        "JOIN spaces s ON s.id = pg.space_id "
        "WHERE l.source_kind = 'issue' AND l.source_id = ? "
        "AND l.target_kind = 'page' AND (" + page_gate + ")"
    )

    def map_reference(row: sqlite3.Row) -> dict[str, Any]:
        status_category = None
        if row["kind"] == "issue":
            status_category = statuses.category_of(
                conn, row["project_id"], row["status"]
            )
        return {
            "kind": row["kind"],
            "id": row["id"],
            "title": row["title"],
            "issue_key": _issue_key(row) if row["kind"] == "issue" else None,
            "status": row["status"],
            "status_category": status_category,
            "priority": row["priority"],
            "space_id": row["space_id"],
            "space_key": row["space_key"],
            "space_name": row["space_name"],
            "body": (
                _excerpt(row["page_body"], PAGE_BODY_LIMIT)
                if row["kind"] == "page"
                else None
            ),
        }

    return _bounded_group(
        conn,
        select_sql=select_sql,
        params=[
            issue_id,
            *issue_gate_params,
            issue_id,
            *page_gate_params,
        ],
        order_by="kind, id",
        limit=REFERENCE_LIMIT,
        mapper=map_reference,
    )


#: How much of a project's description, and how many of the pages it links,
#: travel with each of its issues' work contexts (habit E8.1).
PROJECT_DESCRIPTION_LIMIT = 4_000
PROJECT_PAGES_LIMIT = 3
#: The events that write a project's name and description.
PROJECT_TEXT_VERBS = ("created_project", "edited_project")


def _project_rules(
    conn: sqlite3.Connection,
    project_id: int | None,
    actor: dict | None,
    *,
    inlined: set[int],
) -> dict[str, Any] | None:
    """The issue's project's description, and the pages it links, inline (habit
    E8.1, D61): what an operator writes once, on the project, about how work is
    done there. None when the issue has no project or the project has no
    description.

    In the habit study the operator filed a bug and linked the outcome, not the
    conventions page; the builder on the seat tool set could not open a page,
    searched the disk for the repository, and asked.

    A page is named as the description names it, by ``[[page:N]]`` or by
    ``[[Title]]`` (a title that exactly one live page has), in the order
    written. Only pages ``actor`` may see, not archived, and not already inline
    among the issue's own references (``inlined``); ``visible_total`` counts
    those, before :data:`PROJECT_PAGES_LIMIT`. Read-only."""
    if project_id is None:
        return None
    row = conn.execute(
        "SELECT id, key, name, description FROM projects WHERE id = ?",
        (project_id,),
    ).fetchone()
    if row is None or not (row["description"] or "").strip():
        return None
    description = row["description"]
    named = [
        ref_id for kind, ref_id in links.extract_refs(description) if kind == "page"
    ]
    for key in sorted(
        links.title_keys(description), key=lambda key: description.lower().find(key)
    ):
        found = links.resolve_title_ref(conn, key)
        if found["exists"]:
            named.append(int(found["id"]))
    pages = []
    for page_id in dict.fromkeys(named):
        if page_id in inlined or not access.can_see_page(conn, actor, page_id):
            continue
        page = conn.execute(
            "SELECT pg.id, pg.title, pg.body, pg.space_id, s.key AS space_key, "
            "s.name AS space_name FROM pages pg JOIN spaces s ON s.id = pg.space_id "
            "WHERE pg.id = ? AND pg.archived_at IS NULL",
            (page_id,),
        ).fetchone()
        if page is not None:
            pages.append(
                {
                    "kind": "page",
                    "id": int(page["id"]),
                    "title": page["title"],
                    "space_id": page["space_id"],
                    "space_key": page["space_key"],
                    "space_name": page["space_name"],
                    "body": _excerpt(page["body"], PAGE_BODY_LIMIT),
                }
            )
    return {
        "id": int(row["id"]),
        "key": row["key"],
        "name": row["name"],
        "description": _excerpt(description, PROJECT_DESCRIPTION_LIMIT),
        "pages": {
            "items": pages[:PROJECT_PAGES_LIMIT],
            "visible_total": len(pages),
            "clipped": len(pages) > PROJECT_PAGES_LIMIT,
        },
    }


def _backlinks(
    conn: sqlite3.Connection,
    issue_id: int,
    visible_project_ids: set[int] | None,
    visible_space_ids: set[int] | None,
) -> dict[str, Any]:
    issue_gate, issue_gate_params = _visibility_clause(
        "i", visible_project_ids, "project_id"
    )
    page_gate, page_gate_params = _visibility_clause(
        "pg", visible_space_ids, "space_id"
    )
    select_sql = (
        "SELECT 'issue' AS kind, i.id AS id, i.title, p.key AS project_key, "
        "i.project_seq, NULL AS space_key "
        "FROM links l JOIN issues i ON i.id = l.source_id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "WHERE l.target_kind = 'issue' AND l.target_id = ? "
        "AND l.source_kind = 'issue' AND (" + issue_gate + ") "
        "UNION ALL "
        "SELECT 'page' AS kind, pg.id AS id, pg.title, NULL AS project_key, "
        "NULL AS project_seq, s.key AS space_key "
        "FROM links l JOIN pages pg ON pg.id = l.source_id "
        "JOIN spaces s ON s.id = pg.space_id "
        "WHERE l.target_kind = 'issue' AND l.target_id = ? "
        "AND l.source_kind = 'page' AND (" + page_gate + ")"
    )
    return _bounded_group(
        conn,
        select_sql=select_sql,
        params=[
            issue_id,
            *issue_gate_params,
            issue_id,
            *page_gate_params,
        ],
        order_by="kind, id",
        limit=REFERENCE_LIMIT,
        mapper=lambda row: {
            "kind": row["kind"],
            "id": row["id"],
            "title": row["title"],
            "issue_key": _issue_key(row) if row["kind"] == "issue" else None,
            "space_key": row["space_key"],
        },
    )


def _related(
    conn: sqlite3.Connection, issue_id: int, actor: dict | None
) -> dict[str, Any]:
    """The co-citation shortlist, reshaped to the packet's disclosed-bound idiom.

    ``graph.related_items`` owns the semantics (shared-neighbour count over the
    undirected link graph, direct neighbours excluded, invisible nodes neither
    counted nor conducting); this wrapper only renames its ``total`` to the
    packet's ``visible_total`` so every bounded group here reads the same way.
    """
    related = graph.related_items(
        conn, kind="issue", node_id=issue_id, actor=actor, limit=REFERENCE_LIMIT
    )
    return {
        "items": related["items"],
        "shown": related["shown"],
        "visible_total": related["total"],
        "truncated": related["truncated"],
    }


def _evidence_checks_of(
    conn: sqlite3.Connection,
    issue_id: int,
    report: dict | None,
    project_id: int | None,
    actor: dict | None,
) -> dict[str, Any]:
    """The read-time annotations of a report: evidence labels (only for a report that asks
    for a check) and checklist coverage (only where the actor sees a project checklist)."""
    out: dict[str, Any] = {}
    checks = completion_evidence.evidence_checks(conn, issue_id, report)
    if checks is not None:
        out["evidence_checks"] = checks
    covered = definition_of_done.coverage(conn, project_id, actor=actor, report=report)
    if covered is not None:
        out["checklist_coverage"] = covered
    return out


def _recent_activity(
    conn: sqlite3.Connection,
    issue_id: int,
    actor: dict | None,
    project_id: int | None,
) -> dict[str, Any]:
    gate, gate_params = access.event_visibility_clause(conn, actor, alias="a")
    clauses = ["a.target_kind = 'issue'", "a.target_id = ?"]
    params: list[Any] = [issue_id]
    if gate:
        clauses.insert(0, gate)
        params = [*gate_params, *params]
    total = conn.execute(
        "SELECT COUNT(*) AS n FROM activity a WHERE " + " AND ".join(clauses),
        params,
    ).fetchone()["n"]
    rows = activity.list_activity(
        conn,
        target_kind="issue",
        target_id=issue_id,
        limit=ACTIVITY_LIMIT,
        actor=actor,
    )
    return {
        "items": [
            {
                "id": row["id"],
                "actor_id": row["actor_id"],
                "actor_name": row["actor_name"],
                "verb": row["verb"],
                "target_kind": row["target_kind"],
                "target_id": row["target_id"],
                "detail": _excerpt(row["detail"], ACTIVITY_DETAIL_LIMIT),
                "created_at": row["created_at"],
                "run_id": row["run_id"],
                "parent_run_id": row["parent_run_id"],
                "forked_from_event_id": row["forked_from_event_id"],
                "imported_at": row["imported_at"],
                "reported_completion": lease_commands.reported_completion(row),
                **_evidence_checks_of(
                    conn,
                    issue_id,
                    lease_commands.reported_completion(row),
                    project_id,
                    actor,
                ),
            }
            for row in rows
        ],
        "visible_total": total,
        "clipped": total > len(rows),
    }


def _mark_authors(
    conn: sqlite3.Connection, payload: dict[str, Any], actor: dict | None
) -> None:
    """Give every object here that holds another account's words its
    ``authored_by`` (core/authorship.py): the issue and each issue or page it
    names (by their current text), each comment (its author), each event (its
    actor; null when imported) and the checklist page. Claim handoffs carry
    theirs from claim_handoffs. Looked up in one batch per kind, as ``actor``
    may see them."""
    hierarchy, dependencies = payload["hierarchy"], payload["dependencies"]
    related_issues = [
        *([hierarchy["parent"]] if hierarchy["parent"] is not None else []),
        *hierarchy["children"]["items"],
        *(item for group in dependencies.values() for item in group["items"]),
    ]
    references = [
        *payload["references"]["outgoing"]["items"],
        *payload["references"]["backlinks"]["items"],
        *payload["related"]["items"],
    ]
    checklist = payload.get("definition_of_done")
    project = payload.get("project")
    if project is not None:
        references.extend(project["pages"]["items"])
    issue_ids = [payload["issue"]["id"], *(item["id"] for item in related_issues)]
    issue_ids += [item["id"] for item in references if item["kind"] == "issue"]
    page_ids = [item["id"] for item in references if item["kind"] == "page"]
    if checklist is not None:
        page_ids.append(checklist["page_id"])
    issue_authors = issue_activity.issue_text_authors(conn, issue_ids, actor=actor)
    page_authors = authorship.page_authors(conn, page_ids)
    payload["issue"][authorship.KEY] = issue_authors[payload["issue"]["id"]]
    for item in related_issues:
        item[authorship.KEY] = issue_authors[item["id"]]
    authorship.stamp_references(references, issues=issue_authors, pages=page_authors)
    if checklist is not None:
        checklist[authorship.KEY] = page_authors[checklist["page_id"]]
    if project is not None:
        # Whoever last wrote the project's name or description.
        project[authorship.KEY] = authorship.latest_text_authors(
            conn,
            target_kind="project",
            verbs=PROJECT_TEXT_VERBS,
            ids=[project["id"]],
            actor=actor,
        )[project["id"]]
    # A comment whose text arrived in a bundle has no known author (G3); the
    # mark itself is not part of the packet.
    authorship.stamp(
        conn,
        payload["comments"]["items"],
        id_key="author_id",
        imported_key="imported_at",
    )
    for item in payload["comments"]["items"]:
        item.pop("imported_at", None)
    authorship.stamp(
        conn,
        payload["recent_activity"]["items"],
        id_key="actor_id",
        imported_key="imported_at",
    )


def _has_clipping(value: Any) -> bool:
    if isinstance(value, dict):
        if value.get("clipped") is True or value.get("truncated") is True:
            return True
        return any(_has_clipping(child) for child in value.values())
    if isinstance(value, list):
        return any(_has_clipping(child) for child in value)
    return False


#: What ``brief=True`` keeps: enough to decide, nothing that repeats on every
#: call. The brief packet is a PROJECTION of the full one, never a second
#: build, so a retained value cannot differ from the full packet's and a hidden
#: issue stays hidden on both paths.
BRIEF_KEYS = ("issue", "issue_etag", "dependencies", "warnings", "work_order")
#: Kept by the brief packet when present: present only for the lease's holder.
BRIEF_OPTIONAL_KEYS = ("your_lease",)


def brief_work_context(
    payload: dict[str, Any], *, rules: bool = False
) -> dict[str, Any]:
    """The compact packet: the issue, its ETag, its dependencies, warnings and
    work-order report. With ``rules``, its project's description and pages
    too, second as in the full packet: for a reader that has not been sent
    them and keeps its own memory of what it was (athena-mcp, D95). A claim
    that answered with the brief packet alone left a seat without its
    project's conventions: it stopped reading the full packet, and its
    commits stopped carrying its own name."""
    brief: dict[str, Any] = {
        "schema": payload["schema"],
        "scope": payload["scope"],
        "brief": True,
    }
    for key in BRIEF_KEYS:
        brief[key] = payload[key]
        if key == "issue_etag" and rules and "project" in payload:
            brief["project"] = payload["project"]
    for key in BRIEF_OPTIONAL_KEYS:
        if key in payload:
            brief[key] = payload[key]
    # What CI said, in brief (D86): the state that decides a check.
    if "ci" in payload:
        brief["ci"] = forge.summary(payload["ci"])
    return brief


def _your_lease(
    conn: sqlite3.Connection,
    issue_id: int,
    actor: dict | None,
    open_handoff: dict | None,
) -> dict[str, Any] | None:
    """The caller's own active lease on this issue (AD8): what renew, complete
    and yield need, so a holder does not read the lease again for it.

    ``until`` is the expiry as a fact of state, deliberately not an
    ``expires_at``: the packet's tag stays a function of state, and an
    ``expires_at`` key would add a count of seconds from the clock."""
    if actor is None:
        return None
    lease = leases.get_lease(conn, issue_id)
    if lease is None or not lease["active"] or lease["holder_id"] != actor["id"]:
        return None
    return {
        "generation": lease["generation"],
        "until": packet_time.rfc3339(lease["expires_at"]),
        "open_handoff_token": (
            None if open_handoff is None else open_handoff["handoff_token"]
        ),
    }


def build_work_context(
    conn: sqlite3.Connection,
    ref: str,
    *,
    actor: dict | None,
    brief: bool = False,
    rules: bool = False,
) -> dict[str, Any] | None:
    """Build one deterministic snapshot, or None for missing and hidden roots alike.

    ``brief`` returns :func:`brief_work_context` of the same snapshot, with
    its project's rules when ``rules``."""
    with db.transaction(conn):
        issue = issues.get_by_ref(conn, ref)
        if issue is None or not access.can_see_project_or_backlog(
            conn, actor, issue["project_id"]
        ):
            return None

        visible_project_ids = access.visible_project_filter(conn, actor)
        visible_space_ids = access.visible_space_filter(conn, actor)
        public_issue, issue_etag = issue_etags.resource_and_etag(conn, issue)
        status_category = statuses.category_of(
            conn, issue["project_id"], issue["status"]
        )

        dependencies = _dependencies(conn, issue["id"], visible_project_ids, actor)
        claimant_eligible = lease_commands.claimant_is_eligible(conn, issue, actor)
        handoff_history = claim_handoffs.list_handoffs(conn, issue["id"])
        your_lease = _your_lease(conn, issue["id"], actor, handoff_history["open"])
        payload: dict[str, Any] = {
            "schema": SCHEMA,
            "scope": SCOPE,
            "semantics": copy.deepcopy(SEMANTICS),
            "issue": {
                "id": public_issue["id"],
                "key": public_issue["key"],
                "title": public_issue["title"],
                "description": _excerpt(public_issue["body"], ISSUE_DESCRIPTION_LIMIT),
                "status": public_issue["status"],
                "status_category": status_category,
                "priority": public_issue["priority"],
                "project_id": public_issue["project_id"],
                "project_name": public_issue["project_name"],
                "assignee_id": public_issue["assignee_id"],
                "assignee_name": public_issue["assignee_name"],
                "created_by": public_issue["created_by"],
                "created_at": public_issue["created_at"],
                "archived_at": public_issue["archived_at"],
                "labels": public_issue["labels"],
                # The statuses this issue may be set to: its project's ordered
                # menu (the built-in set for a backlog issue). update_issue
                # refuses any other name and lists these in valid_statuses.
                "project_statuses": [
                    {"name": row["name"], "category": row["category"]}
                    for row in statuses.list_statuses(conn, issue["project_id"])
                ],
            },
            "issue_etag": issue_etag,
            "seat_slug": fleet_roster.seat_slug_for_email(
                conn, None if actor is None else actor.get("email")
            ),
            "protocol": dict(PROTOCOL),
            "how_to_claim": {
                "claimant_prerequisite": {
                    "satisfied_at_read": claimant_eligible,
                    "policy": CLAIMANT_POLICY,
                    "next_operation": (
                        "you hold it: renew with claim_issue and your_lease.generation, "
                        "or complete_claim or yield_claim with it"
                        if your_lease is not None
                        else "claim_issue with issue_etag"
                        if claimant_eligible
                        else "request assignment or contributor delegation from an authorized actor"
                    ),
                    "meaning": CLAIMANT_MEANING,
                },
                **HOW_TO_CLAIM,
            },
            "runbook": runbook_hints.runbook_narration(conn, issue["id"], actor=actor),
            # What was learned on this issue, its parent and its siblings (W5):
            # a rule from the slice beside this one reaches whoever takes this.
            "learnings": related_learnings.related_learnings(
                conn,
                issue=issue,
                actor=actor,
                visible_project_ids=visible_project_ids,
            ),
            "complete_does_not_close_issue": True,
            "warnings": [],
            # Which of the six work-order parts the WHOLE body has as headings
            # (W3, D21; aegis/work_order.py states the rule). Part names only:
            # no body text. Advisory: it refuses nothing and adds no warning.
            "work_order": work_order.report(issue["body"]),
            "hierarchy": _hierarchy(conn, issue, actor, visible_project_ids),
            "dependencies": dependencies,
            "contributors": _contributors(conn, issue["id"]),
            "attachments": _attachments(conn, issue["id"]),
            "comments": _comments(conn, issue["id"]),
            "references": {
                "outgoing": _outgoing_references(
                    conn,
                    issue["id"],
                    visible_project_ids,
                    visible_space_ids,
                ),
                "backlinks": _backlinks(
                    conn,
                    issue["id"],
                    visible_project_ids,
                    visible_space_ids,
                ),
            },
            # Co-citation, not links: what cites what this cites without an
            # edge to it yet. Direct neighbours live in `references` above;
            # this is the cluster the references cannot show. Derived at read
            # time by core/graph, same visibility rules, bound disclosed.
            "related": _related(conn, issue["id"], actor),
            "recent_activity": _recent_activity(
                conn, issue["id"], actor, issue["project_id"]
            ),
            "claim_handoffs": handoff_history,
        }
        if your_lease is not None:
            payload["your_lease"] = your_lease
        inherited = _inherited_work_order(conn, issue, actor, payload["work_order"])
        if inherited is not None:
            payload["work_order"] = {**payload["work_order"], "inherited": inherited}

        # Present only when the project has a checklist this actor may see, so a project
        # without one returns exactly the payload (and ETag) it always did.
        checklist = definition_of_done.checklist(conn, issue["project_id"], actor=actor)
        if checklist is not None:
            payload["definition_of_done"] = checklist
        # Present only when the project has a description (habit E8.1), for the
        # same reason: a project without one answers what it always did.
        project_rules = _project_rules(
            conn,
            issue["project_id"],
            actor,
            inlined={
                item["id"]
                for item in payload["references"]["outgoing"]["items"]
                if item["kind"] == "page"
            },
        )
        if project_rules is not None:
            payload["project"] = project_rules
        _mark_authors(conn, payload, actor)

        warnings: list[str] = []
        if issue["archived_at"] is not None:
            warnings.append("archived")
        if not issue["body"].strip():
            warnings.append("empty_description")
        if issue["assignee_id"] is None:
            warnings.append("no_accountable_assignee")
        if dependencies["open_blockers"]["visible_total"]:
            warnings.append("visible_open_blockers")
        if handoff_history["open"] is not None:
            warnings.append("open_claim_handoff")
        if status_category is None:
            warnings.append("unknown_status_category")
        if _has_clipping(payload):
            warnings.append("context_clipped")
        payload["warnings"] = warnings
        # What the forge said its CI made of the issue's newest commit
        # (operator specification O6). Present only when a source reported
        # one, so an issue without CI answers what it always did. Up front
        # (D86): last in the packet, after the history, nobody read it.
        ci = forge.newest_ci(conn, [issue["id"]]).get(issue["id"])
        if ci is not None:
            payload["ci"] = ci
        # Brief warnings are computed from the unchanged brief-era payload.
        # New bounded review history cannot introduce context_clipped there.
        if brief:
            return brief_work_context(payload, rules=rules)
        if ci is not None and ci["checks"]["clipped"]:
            if "context_clipped" not in warnings:
                warnings.append("context_clipped")
        requests = review_request_projection.visible_requests(
            conn, actor=actor, lane="review_issue", scope_id=issue["id"]
        )
        if requests is not None:
            payload["review_request"] = requests["items"][0]
        tracking = review_queue.issue_review_tracking(
            conn, issue_id=issue["id"], actor=actor
        )
        if tracking is not None:
            payload["review_tracking"] = tracking
            if _has_clipping(tracking) and "context_clipped" not in warnings:
                warnings.append("context_clipped")
        return payload
