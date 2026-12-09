"""The sprints table, kept as data from an earlier Athena.

A sprint was a project's time-boxed iteration. Nothing makes, starts or
completes one any more, and no surface shows an issue's sprint: the table, its
rows and ``issues.sprint_id`` stay as data, and a project's export still
carries them. Two writes keep them sound: a project move clears an issue's
sprint (``issues.set_project``), and a project's delete takes its sprints with
it (``delete_for_project``).
"""

from __future__ import annotations

import sqlite3


def get_sprint(conn: sqlite3.Connection, sprint_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM sprints WHERE id = ?", (sprint_id,)).fetchone()
    return dict(row) if row else None


def delete_for_project(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    """Remove the sprints a project holds, uncommitted; returns the rows removed.

    Only for the project's own delete, and only once no issue is in any of
    them (``issues.take_out_of_sprints_of``): ``issues.sprint_id`` would refuse
    the delete otherwise. Nothing else can remove a sprint, and a row left
    behind would keep its project from ever being deleted."""
    removed = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM sprints WHERE project_id = ? ORDER BY id", (project_id,)
        ).fetchall()
    ]
    conn.execute("DELETE FROM sprints WHERE project_id = ?", (project_id,))
    return removed
