"""Data access for issue comments.

All comment SQL lives here, mirroring aegis/issues.py. A comment is append-only:
it belongs to one issue and one author, and listing joins the author's name so
the UI can show "who said it" without a second lookup.
"""

from __future__ import annotations

import sqlite3

# Every read returns the author's display name alongside the row, so callers
# never have to resolve author_id -> name themselves.
_SELECT = (
    "SELECT c.*, u.name AS author_name, u.is_agent AS author_is_agent "
    "FROM comments c JOIN users u ON u.id = c.author_id"
)


def _comment(row: sqlite3.Row) -> dict:
    """One comment, with ``authored_by`` (core/authorship.py): only its author
    may edit a comment, so the author wrote its current text, unless that text
    arrived in a bundle (``imported_at``, G3): then ``null``, since the author
    column names only the local account the import matched."""
    comment = dict(row)
    is_agent = comment.pop("author_is_agent")
    imported = comment.pop("imported_at", None) is not None
    comment["authored_by"] = (
        None if imported else {"id": comment["author_id"], "is_agent": bool(is_agent)}
    )
    return comment


def add_comment(
    conn: sqlite3.Connection,
    *,
    issue_id: int,
    author_id: int,
    body: str,
    commit: bool,
) -> dict:
    """Append a comment and return it. Raises sqlite3.IntegrityError if the
    issue or author doesn't exist (the foreign keys refuse the orphan). ``commit=False``
    lets an audited command fold the insert and its activity event into one transaction."""
    cur = conn.execute(
        "INSERT INTO comments (issue_id, author_id, body) VALUES (?, ?, ?)",
        (issue_id, author_id, body),
    )
    comment_id = cur.lastrowid
    assert comment_id is not None
    if commit:
        conn.commit()
    comment = get_comment(conn, comment_id)
    assert comment is not None
    return comment


def get_comment(conn: sqlite3.Connection, comment_id: int) -> dict | None:
    row = conn.execute(f"{_SELECT} WHERE c.id = ?", (comment_id,)).fetchone()
    return _comment(row) if row else None


def update_comment(
    conn: sqlite3.Connection, comment_id: int, *, body: str, commit: bool
) -> dict | None:
    """Replace a comment's body and return it, or None if no comment has that id.
    Author-ownership (only the author may edit) is enforced at the boundary, not
    here — this function just writes. ``commit=False`` lets an audited command fold the
    edit and its activity event into one transaction."""
    # The new text is the author's own: it no longer arrived in a bundle (G3).
    cur = conn.execute(
        "UPDATE comments SET body = ?, imported_at = NULL WHERE id = ?",
        (body, comment_id),
    )
    if commit:
        conn.commit()
    if cur.rowcount == 0:
        return None
    return get_comment(conn, comment_id)


def delete_comment(conn: sqlite3.Connection, comment_id: int, *, commit: bool) -> bool:
    """Delete a comment. Returns True if a row was removed, False if no comment
    had that id (so the caller can answer 404). ``commit=False`` lets an audited command
    fold the delete and its activity event into one transaction."""
    cur = conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
    if commit:
        conn.commit()
    return cur.rowcount > 0


def list_comments(conn: sqlite3.Connection, issue_id: int) -> list[dict]:
    """An issue's comments, oldest first (id order = chronological)."""
    rows = conn.execute(
        f"{_SELECT} WHERE c.issue_id = ? ORDER BY c.id", (issue_id,)
    ).fetchall()
    return [_comment(row) for row in rows]


def newest_by(conn: sqlite3.Connection, issue_id: int, author_id: int) -> dict | None:
    """The newest comment ``author_id`` wrote on the issue here (not one that
    arrived in a bundle), or None: one seek down the issue's own comments."""
    row = conn.execute(
        f"{_SELECT} WHERE c.issue_id = ? AND c.author_id = ? "
        "AND c.imported_at IS NULL ORDER BY c.id DESC LIMIT 1",
        (issue_id, author_id),
    ).fetchone()
    return None if row is None else _comment(row)


def newest_page_by(
    conn: sqlite3.Connection, issue_id: int, author_id: int, *, limit: int
) -> tuple[list[dict], int]:
    """The newest ``limit`` comments ``author_id`` wrote on the issue, newest
    first, and how many they wrote on it in all."""
    rows = conn.execute(
        f"{_SELECT} WHERE c.issue_id = ? AND c.author_id = ? ORDER BY c.id DESC LIMIT ?",
        (issue_id, author_id, limit),
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) AS n FROM comments WHERE issue_id = ? AND author_id = ?",
        (issue_id, author_id),
    ).fetchone()["n"]
    return [_comment(row) for row in rows], int(total)


def said_at(
    conn: sqlite3.Connection,
    issue_id: int,
    author_id: int,
    *,
    at: str,
    event_id: int,
    chars: int,
) -> dict | None:
    """The comment ``author_id`` wrote on the issue here with the
    ``commented`` event ``event_id``, stamped ``at`` (the event carries no
    words of its own, nor its comment's id): the newest of theirs no later
    than it, stepping back one for each later comment event of theirs on the
    issue in that same second. As ``{id, excerpt, body_chars}`` with the
    first ``chars`` characters, or None. A comment edited since reads as it
    is now."""
    row = conn.execute(
        "SELECT id, substr(body, 1, ?) AS excerpt, length(body) AS body_chars "
        "FROM comments WHERE issue_id = ? AND author_id = ? "
        "AND imported_at IS NULL AND created_at <= ? ORDER BY id DESC LIMIT 1 "
        "OFFSET (SELECT COUNT(*) FROM activity later "
        "WHERE later.target_kind = 'issue' AND later.target_id = ? "
        "AND later.actor_id = ? AND later.verb = 'commented' "
        "AND later.imported_at IS NULL AND later.created_at = ? AND later.id > ?)",
        (chars, issue_id, author_id, at, issue_id, author_id, at, event_id),
    ).fetchone()
    if row is None or not row["excerpt"].strip():
        return None
    return {
        "id": int(row["id"]),
        "excerpt": row["excerpt"],
        "body_chars": int(row["body_chars"]),
    }


def count_by_others(
    conn: sqlite3.Connection, issue_ids: list[int], *, reader_id: int
) -> dict[int, int]:
    """How many comments each issue holds that ``reader_id`` did not write;
    an issue with none is absent."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    rows = conn.execute(
        "SELECT issue_id, COUNT(*) AS n FROM comments "
        f"WHERE issue_id IN ({placeholders}) AND author_id != ? GROUP BY issue_id",
        [*issue_ids, reader_id],
    ).fetchall()
    return {int(row["issue_id"]): int(row["n"]) for row in rows}


#: The REST comment list's bounds (H6): a page of whole comments a call.
LIST_DEFAULT_LIMIT = 50
LIST_MAX_LIMIT = 200


def list_comments_page(
    conn: sqlite3.Connection, issue_id: int, *, limit: int, after_id: int = 0
) -> tuple[list[dict], bool]:
    """At most ``limit`` of an issue's comments after the comment ``after_id``,
    oldest first, and whether more follow. Ids only grow, so a comment written
    between two pages lands after every row already read."""
    rows = conn.execute(
        f"{_SELECT} WHERE c.issue_id = ? AND c.id > ? ORDER BY c.id LIMIT ?",
        (issue_id, after_id, limit + 1),
    ).fetchall()
    return [_comment(row) for row in rows[:limit]], len(rows) > limit
