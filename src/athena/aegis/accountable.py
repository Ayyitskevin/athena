"""Who answers for a holder's work on an issue.

A lease is held by one account, and other accounts answer for what happens to
it: the issue's assignee, and the account that delegated the issue to the
holder. A signal about the holder (its budget ran out, it keeps renewing with
no recorded work) is told to them, never to the holder, and only to an account
that still exists and may still see the issue.

Work a holder completed and left open waits on a wider circle
(:func:`checkers`): those two, the issue's creator, and whoever answers for
its parent.
"""

from __future__ import annotations

import sqlite3

from athena.core import access, users


def answering_for(
    conn: sqlite3.Connection, *, holder_id: int, issue_id: int
) -> list[int]:
    """The accounts that answer for ``holder_id``'s work on this issue and may
    still see it: the assignee and the account that delegated it to the
    holder. Never the holder."""
    row = conn.execute(
        "SELECT i.project_id, i.assignee_id, "
        "(SELECT c.added_by FROM issue_contributors c "
        "WHERE c.issue_id = i.id AND c.user_id = ?) AS delegated_by "
        "FROM issues i WHERE i.id = ?",
        (holder_id, issue_id),
    ).fetchone()
    if row is None:
        return []
    recipients = []
    for user_id in {row["assignee_id"], row["delegated_by"]} - {None, holder_id}:
        user = users.get_user(conn, int(user_id))
        if user is None or user.get("removed_at") is not None:
            continue
        if access.can_see_project_or_backlog(conn, user, row["project_id"]):
            recipients.append(int(user_id))
    return sorted(recipients)


def checkers(conn: sqlite3.Connection, *, actor: dict, issue_id: int) -> list[dict]:
    """The accounts on whose desk an issue ``actor`` completed and left open
    now waits (habit E5.2), as ``{id, name}``: its assignee, its creator and
    the account that delegated it to the actor, then its parent's assignee and
    creator. Never the actor. Empty when nobody else answers for it.

    The accounts ``ready_queue.build_to_check`` reads the issue for, and only
    those that still exist and may see it, so a name here is a desk the issue
    is on. The parent's accounts are named only when the actor may see the
    parent: a parent it cannot see reads as none."""
    me = int(actor["id"])
    row = conn.execute(
        "SELECT i.assignee_id, i.created_by, i.parent_id, "
        "(SELECT c.added_by FROM issue_contributors c "
        "WHERE c.issue_id = i.id AND c.user_id = ?) AS delegated_by "
        "FROM issues i WHERE i.id = ?",
        (me, issue_id),
    ).fetchone()
    if row is None:
        return []
    ids = [row["assignee_id"], row["created_by"], row["delegated_by"]]
    parent_id = row["parent_id"]
    if parent_id is not None and access.can_see_issue(conn, actor, int(parent_id)):
        parent = conn.execute(
            "SELECT assignee_id, created_by FROM issues WHERE id = ?", (parent_id,)
        ).fetchone()
        if parent is not None:
            ids += [parent["assignee_id"], parent["created_by"]]
    found = []
    for user_id in dict.fromkeys(int(i) for i in ids if i is not None):
        if user_id == me:
            continue
        user = users.get_user(conn, user_id)
        if user is None or user.get("removed_at") is not None:
            continue
        if access.can_see_issue(conn, user, issue_id):
            found.append({"id": user_id, "name": user["name"]})
    return found
