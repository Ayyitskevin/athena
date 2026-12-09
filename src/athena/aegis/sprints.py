"""Reads of the sprints table, and the one write left to it.

A sprint is a project's time-boxed iteration. Sprints can no longer be made,
started or completed: the planning pages and their API were cut. The table and
its rows stay, and an issue still carries its sprint (``issues.sprint_id``,
owned by issues.py), so the reads that answer for an issue's sprint are here.
The one write is a project's delete taking its sprints with it.
"""

from __future__ import annotations

import sqlite3

ACTIVE = "active"


def get_sprint(conn: sqlite3.Connection, sprint_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM sprints WHERE id = ?", (sprint_id,)).fetchone()
    return dict(row) if row else None


def list_sprints(
    conn: sqlite3.Connection,
    *,
    project_id: int | None = None,
    state: str | None = None,
) -> list[dict]:
    """Sprints, newest first. Optionally scoped to one project and/or one state."""
    clauses: list[str] = []
    params: list = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if state is not None:
        clauses.append("state = ?")
        params.append(state)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM sprints{where} ORDER BY id DESC", params
    ).fetchall()
    return [dict(row) for row in rows]


def delete_for_project(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    """Remove the sprints a project holds, uncommitted; returns the rows removed.

    Only for the project's own delete, and only once no issue is in any of
    them (``issues.count_issues_in_sprints_of``): ``issues.sprint_id`` would
    refuse the delete otherwise. Nothing else can remove a sprint, and a row
    left behind would keep its project from ever being deleted."""
    removed = list_sprints(conn, project_id=project_id)
    conn.execute("DELETE FROM sprints WHERE project_id = ?", (project_id,))
    return removed
