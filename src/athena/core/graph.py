"""Related items: what an issue or page is near in the link graph.

``links`` already stores every edge between issues and pages. Backlinks answer
"what points at this?" one hop at a time. ``related_items`` answers "what else
is about the same thing?": items that share linked neighbours with the focus
and are not linked to it directly. A work context carries the answer.

Two rules hold:

  * **Bounded, always.** One focus, two hops, a short list. When the bound
    cuts the list, the answer says so with a count.
  * **Visibility is the viewer's.** Every node is gated with the same predicates
    as every other read, DURING the walk rather than after it. A node the
    viewer cannot see is not a node, and the walk does not continue through it,
    so a hidden item never shapes the answer.

Like ``links`` and ``search``, this lives in core/ because it deliberately knows
about both issues and pages, and reads their tables directly rather than
importing aegis/mentor.
"""

from __future__ import annotations

import sqlite3

from athena.core import access

# The kinds a graph node can be, and the table each lives in. Fixed literals,
# never caller input, so interpolating them into SQL is safe.
_TABLE = {"issue": "issues", "page": "pages"}

# Bounds for the related-items read. Ten is a shortlist a human or an agent
# actually reads; anything longer is the hairball again, one list at a time.
DEFAULT_RELATED_LIMIT = 10
MAX_RELATED_LIMIT = 25


def _exists_and_visible(
    conn: sqlite3.Connection, actor: dict | None, kind: str, node_id: int
) -> bool:
    """Whether this node is a real row the actor may see.

    Both halves matter. ``links`` resolves lazily, so an edge may point at a
    target that never existed or has since been deleted; a graph of *things*
    should not sprout titleless ghosts. And visibility is checked here, at
    traversal time, so an invisible node neither renders nor conducts a path.
    """
    table = _TABLE.get(kind)
    if table is None:
        return False
    row = conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (node_id,)).fetchone()
    if row is None:
        return False
    if kind == "issue":
        return access.can_see_issue(conn, actor, node_id)
    return access.can_see_page(conn, actor, node_id)


def _neighbours(
    conn: sqlite3.Connection, kind: str, node_id: int
) -> list[tuple[str, int]]:
    """Every node one hop away, in either direction, deterministically ordered.

    The graph is drawn UNDIRECTED: for "what neighbourhood am I in", an inbound
    reference and an outbound one are the same adjacency. Direction is preserved
    on the edges themselves, so an arrowhead can still show which way the
    reference points.
    """
    rows = conn.execute(
        "SELECT target_kind AS k, target_id AS i FROM links "
        "WHERE source_kind = ? AND source_id = ? "
        "UNION "
        "SELECT source_kind AS k, source_id AS i FROM links "
        "WHERE target_kind = ? AND target_id = ? "
        "ORDER BY k, i",
        (kind, node_id, kind, node_id),
    ).fetchall()
    return [(r["k"], r["i"]) for r in rows]


def _titles(conn: sqlite3.Connection, kind: str, ids: list[int]) -> dict[int, dict]:
    """Titles and per-kind context for a batch of nodes, one query per kind."""
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    if kind == "issue":
        rows = conn.execute(
            f"SELECT i.id, i.title, i.status, i.project_seq, p.key AS project_key "
            f"FROM issues i LEFT JOIN projects p ON p.id = i.project_id "
            f"WHERE i.id IN ({placeholders})",
            ids,
        ).fetchall()
        out = {}
        for r in rows:
            key = (
                f"{r['project_key']}-{r['project_seq']}"
                if r["project_key"] and r["project_seq"] is not None
                else None
            )
            out[r["id"]] = {"title": r["title"], "key": key, "status": r["status"]}
        return out
    rows = conn.execute(
        f"SELECT pg.id, pg.title, s.key AS space_key FROM pages pg "
        f"JOIN spaces s ON s.id = pg.space_id WHERE pg.id IN ({placeholders})",
        ids,
    ).fetchall()
    return {
        r["id"]: {"title": r["title"], "key": None, "space_key": r["space_key"]}
        for r in rows
    }


def related_items(
    conn: sqlite3.Connection,
    *,
    kind: str,
    node_id: int,
    actor: dict | None,
    limit: int = DEFAULT_RELATED_LIMIT,
) -> dict:
    """What cites what this cites, but is not yet connected to it.

    Co-citation over the existing ``links`` rows, derived entirely at read
    time: a candidate is related when it shares at least one link-neighbour
    with the focus, counted over the undirected adjacency of the links.
    **Direct neighbours are excluded on purpose** — they already show
    as references and backlinks, so this list answers only the question those
    cannot: what belongs to the same cluster without an edge saying so yet.
    No embeddings, no stored score, no new table; edit a body and the answer
    moves with the links it re-derives.

    Ranked by shared-neighbour count (descending), ties on ``(kind, id)`` so
    the list is deterministic. Bounded, with ``total`` counting every visible
    candidate the limit cut.

    Visibility holds in both roles: an
    invisible candidate is not a result, and an invisible intermediate does
    not CONDUCT — a hidden page linking two issues must not raise their
    relatedness, or the score itself becomes an existence oracle for things
    the viewer cannot see.

    A missing or hidden focus returns the same empty payload (``focus: None``),
    so this read is not a probe either.
    """
    limit = max(1, min(limit, MAX_RELATED_LIMIT))

    empty: dict = {
        "focus": None,
        "items": [],
        "shown": 0,
        "total": 0,
        "truncated": False,
        "limit": limit,
    }
    if not _exists_and_visible(conn, actor, kind, node_id):
        return empty

    focus = (kind, node_id)
    direct = _neighbours(conn, kind, node_id)
    excluded = {focus, *direct}

    shared: dict[tuple[str, int], int] = {}
    for neighbour in direct:
        if not _exists_and_visible(conn, actor, neighbour[0], neighbour[1]):
            continue  # invisible intermediates do not conduct
        for candidate in _neighbours(conn, neighbour[0], neighbour[1]):
            if candidate in excluded:
                continue
            shared[candidate] = shared.get(candidate, 0) + 1

    visible = [
        (node, count)
        for node, count in shared.items()
        if _exists_and_visible(conn, actor, node[0], node[1])
    ]
    visible.sort(key=lambda pair: (-pair[1], pair[0]))
    kept = visible[:limit]

    context = {
        k: _titles(conn, k, [n[1] for n, _ in kept if n[0] == k]) for k in _TABLE
    }
    items = []
    for node, count in kept:
        ctx = context[node[0]].get(node[1], {})
        items.append(
            {
                "kind": node[0],
                "id": node[1],
                "title": ctx.get("title") or "",
                "key": ctx.get("key"),
                "status": ctx.get("status"),
                "space_key": ctx.get("space_key"),
                "shared": count,
            }
        )
    return {
        "focus": {"kind": kind, "id": node_id},
        "items": items,
        "shown": len(items),
        "total": len(visible),
        "truncated": len(items) < len(visible),
        "limit": limit,
    }
