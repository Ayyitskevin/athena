"""REST inbox with read-time row state, composed from core notifications and Aegis issues.

Core owns the inbox rows and their visibility gate. This route adds ``target_state``
to each row (see ``athena.aegis.notification_state``). It replaces the plain inbox
route that used to live in core, so ``GET /notifications`` has exactly one owner.

The response model is core's ``NotificationOut``, so the documented schema keeps its
name and gains one additive field. The route keeps the ``core`` tag so the generated
API documentation groups it where it was before.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from athena.aegis import notification_groups, notification_state
from athena.core import list_cursor, notifications
from athena.core.deps import get_conn
from athena.core.identity import current_actor
from athena.core.notifications_api import NotificationOut
from athena.core.refusals import Refusal

router = APIRouter(tags=["core"])

#: The grouped inbox's cursor (D2): the oldest notification id the previous
#: scan read; the next scan reads the rows below it.
_GROUPED_CURSOR = "notification_groups"


@router.get("/notifications", response_model=list[NotificationOut])
def inbox(
    unread: bool = Query(False, description="only unread notifications"),
    limit: int = Query(50, ge=1, le=200),
    actor: dict = Depends(current_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict]:
    rows = notifications.list_notifications(
        conn, actor["id"], unread_only=unread, limit=limit, actor=actor
    )
    rows = notification_state.annotate_inbox(conn, actor["id"], rows)
    # Each comment's notice says what was said (D97): an operator ending the
    # day read this inbox, then every thread it named, to learn that.
    return notification_state.with_comments(conn, rows, every=True)


class NotificationGroupOut(BaseModel):
    target_kind: str
    target_id: int
    count: int = Field(description="rows on this target among those scanned")
    unread: int
    verbs: list[str] = Field(description="the verbs among them, newest first")
    newest: NotificationOut
    unread_ids: list[int] = Field(
        description="send as `ids` to POST /notifications/read_all to acknowledge "
        "this group and nothing else"
    )


class NotificationGroupsOut(BaseModel):
    items: list[NotificationGroupOut]
    complete: bool = Field(
        description="false: the scan stopped before the end of the inbox, so an "
        "older row of a listed target may not be counted"
    )
    rows_scanned: int
    oldest_id_scanned: int | None
    next_cursor: str | None = Field(
        description="when the scan stopped before the end of the inbox: send it "
        "back as `cursor` to group the rows below the oldest one scanned"
    )
    has_more: bool = Field(description="rows below this scan remain")


@router.get("/notifications/grouped", response_model=NotificationGroupsOut)
def grouped_inbox(
    unread: bool = Query(False, description="only unread notifications"),
    limit: int = Query(50, ge=1, le=200, description="at most this many groups"),
    cursor: str | None = Query(
        None,
        max_length=list_cursor.MAX_CURSOR_CHARS,
        description="the previous page's next_cursor, unchanged; omit for the first page",
    ),
    actor: dict = Depends(current_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """The inbox one row per target (AD12): its row count, unread count, verbs,
    newest row in full, and the unread ids that acknowledge just that group.
    Scans the newest 200 rows; `complete` says whether that was all of them.
    While `has_more` is true, send `next_cursor` back as `cursor` to group the
    next 200 (D2): a target may then appear again, counted from those rows."""
    before = None
    if cursor is not None:
        try:
            (before,) = list_cursor.decode(cursor, _GROUPED_CURSOR, (int,))
        except list_cursor.CursorError as exc:
            raise Refusal(
                status_code=422, detail=str(exc), code="validation_error"
            ) from exc
    grouped = notification_groups.grouped_inbox(
        conn, actor, unread_only=unread, limit=limit, before=before
    )
    oldest = grouped["oldest_id_scanned"]
    has_more = not grouped["complete"] and oldest is not None
    return {
        **grouped,
        "next_cursor": (
            list_cursor.encode(_GROUPED_CURSOR, [oldest]) if has_more else None
        ),
        "has_more": has_more,
    }
