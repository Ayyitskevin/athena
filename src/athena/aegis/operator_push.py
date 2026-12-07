"""What blocks agents, pushed to the operator (operator specification O4.1).

An operator supervising agents is not watching the cockpit. Four things stop
an agent until a person acts: an approval it waits for, a question it asked
the operator, a run control that expired before it was read, and a claim that
lapsed. Each is a row of the ranked attention queue (``fleet_attention``), and
each is pushed once, as one plain line and a link, to the topic the operator
configured (``ATHENA_NOTIFY_URL``): an ntfy topic, or a Slack-compatible
incoming webhook (``ATHENA_NOTIFY_FORMAT=slack``).

A row is known by its signal, its source and its freshness
(``operator_pushes``), so a request asked again is pushed again and the same
one is not. A pass with more than ``BURST`` new rows sends one message that
counts them, so turning the push on over a backlog sends one message. Only a
send that succeeded is recorded; a failed one is tried on the next pass.

A push waits ``HOLD_SECONDS`` after the one before it (P4): what became due
in the meantime goes on the first pass after that, and a question answered
in the meantime, which no longer waits on the operator, is never sent. In the
measured runs two agents asked three questions within ten seconds; the
operator opened Athena on the first push and answered all three, and the
other two pushes then opened a second session that found nothing to do.

It posts through the webhook subsystem's poster (pinned address, no
redirects, private hosts only by ``ATHENA_EGRESS_PRIVATE_HOSTS``) and runs as
a background loop in the one process that holds the loops' lock.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
import json
import logging
from pathlib import Path
import sqlite3

from athena import config
from athena.aegis import fleet_attention
from athena.core import db, users, webhooks

logger = logging.getLogger(__name__)

#: The rows that are pushed: what each is called, alone and counted.
KINDS: dict[str, tuple[str, str, str]] = {
    # signal: (title, one, many)
    "pending_approval": ("approval waiting", "approval", "approvals"),
    "awaiting_input": ("a question for you", "question", "questions"),
    "run_control_unread": (
        "a run control expired unread",
        "expired run control",
        "expired run controls",
    ),
    "claim_needs_attention": ("a claim lapsed", "lapsed claim", "lapsed claims"),
}
#: A pass with more new rows than this sends one message that counts them.
BURST = 5
#: How long a push waits after the one before it (P4).
HOLD_SECONDS = 120
#: Where a counted message points: the dashboard's attention card.
DASHBOARD = "/aegis/dashboard#fleet-attention-heading"
#: The ranked queue's own bound on one read.
READ_LIMIT = 100

Poster = Callable[[str, bytes, dict], tuple[bool, str | None]]
Row = fleet_attention.AttentionRankItem


@dataclass(frozen=True, slots=True)
class Message:
    """One push: a title, a line, the cockpit path it links to, and the rows
    it reports, which are recorded as sent once it is."""

    title: str
    line: str
    path: str
    rows: tuple[Row, ...]


def operator(conn: sqlite3.Connection) -> dict | None:
    """Whom the queue is read as: the lowest-numbered administrator who can
    act (not paused, not removed), whose read sees the whole fleet."""
    row = conn.execute(
        "SELECT id FROM users WHERE role = ? AND paused_at IS NULL "
        "AND removed_at IS NULL ORDER BY id LIMIT 1",
        (users.ADMIN_ROLE,),
    ).fetchone()
    return None if row is None else users.get_user(conn, row["id"])


def waits_on_the_operator(row: Row) -> bool:
    """Whether a queue row is one the push sends. An answered question waits
    on its agent, not the operator; a claim is pushed for a lapsed lease, not
    for a missed check-in alone, which is not a decision."""
    if row.signal == "awaiting_input":
        return row.next_action != "none"
    if row.signal == "claim_needs_attention":
        return "lease_expired" in row.reason.split("; ")
    return row.signal in KINDS


def due(conn: sqlite3.Connection, *, now: datetime | None = None) -> list[Row]:
    """The rows that wait on the operator and have not been pushed."""
    actor = operator(conn)
    if actor is None:
        return []
    ranking = fleet_attention.build_attention_ranking(
        conn, signals=set(KINDS), actor=actor, now=now, limit=READ_LIMIT
    )
    return [
        row
        for row in ranking["items"]
        if waits_on_the_operator(row) and not _sent(conn, row)
    ]


def messages(rows: Sequence[Row]) -> list[Message]:
    """One message per row, or one that counts them when there are more than
    ``BURST``."""
    if len(rows) <= BURST:
        return [
            Message(
                title=KINDS[row.signal][0],
                line=row.reason,
                path=row.link or row.source_link or DASHBOARD,
                rows=(row,),
            )
            for row in rows
        ]
    counts: Counter[str] = Counter(str(row.signal) for row in rows)
    parts = [
        f"{counts[signal]} {one if counts[signal] == 1 else many}"
        for signal, (_title, one, many) in KINDS.items()
        if counts[signal]
    ]
    return [
        Message(
            title=f"{len(rows)} things wait for you",
            line=", ".join(parts),
            path=DASHBOARD,
            rows=tuple(rows),
        )
    ]


def wire(message: Message, *, fmt: str, base: str) -> tuple[bytes, dict[str, str]]:
    """The body and headers one message is posted with. The link is the
    public base URL and the path, or the path alone when no base is set."""
    title = f"Athena: {message.title}"
    link = f"{base}{message.path}" if base else message.path
    if fmt == "slack":
        text = f"{title}: {message.line} {link}"
        # Slack reads <, > and & as markup; a reason is text.
        for raw, escaped in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;")):
            text = text.replace(raw, escaped)
        return json.dumps({"text": text}).encode("utf-8"), {
            "Content-Type": "application/json"
        }
    headers = {
        "Content-Type": "text/plain; charset=utf-8",
        "Title": title,
        "Tags": "athena",
    }
    if base:
        headers["Click"] = link
        return message.line.encode("utf-8"), headers
    return f"{message.line} ({message.path})".encode("utf-8"), headers


def run_pass(
    conn: sqlite3.Connection,
    *,
    url: str,
    fmt: str,
    base: str,
    poster: Poster,
    now: datetime | None = None,
) -> int:
    """Push what is due; the number of rows sent. A failed send stops the
    pass and records nothing for it, so the next pass sends it again. Within
    ``HOLD_SECONDS`` of the last push nothing is sent: a pass after that
    sends what still waits."""
    if _held(conn):
        return 0
    sent = 0
    for message in messages(due(conn, now=now)):
        body, headers = wire(message, fmt=fmt, base=base)
        ok, reason = poster(url, body, headers)
        if not ok:
            # The URL is not logged: a Slack-compatible one is a secret.
            logger.warning(
                "operator push failed (%s); it is tried again next pass", reason
            )
            break
        _record(conn, message.rows)
        sent += len(message.rows)
    return sent


def push_pass(db_path: str | Path) -> int:
    """One pass with the configured topic and the real poster, on its own
    connection; the loop runs it in a worker thread."""
    conn = db.connect(db_path)
    try:
        return run_pass(
            conn,
            url=config.NOTIFY_URL,
            fmt=config.NOTIFY_FORMAT,
            base=config.public_base_url(),
            poster=webhooks.urllib_poster(config.WEBHOOK_TIMEOUT_SECONDS),
        )
    finally:
        conn.close()


async def push_loop(db_path: str | Path) -> None:
    """Forever: a pass, then ``ATHENA_NOTIFY_INTERVAL`` seconds. A pass that
    raises is logged and the loop goes on; shutdown cancels it."""
    while True:
        try:
            await asyncio.to_thread(push_pass, db_path)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — a failed pass must not stop the loop
            logger.warning("operator push pass failed; loop continues", exc_info=True)
        await asyncio.sleep(config.NOTIFY_INTERVAL_SECONDS)


def _held(conn: sqlite3.Connection) -> bool:
    """Whether the last push went out less than ``HOLD_SECONDS`` ago: the
    newest row, by its key, since rows are only ever added."""
    row = conn.execute(
        "SELECT sent_at > datetime('now', ?) AS recent FROM operator_pushes "
        "ORDER BY id DESC LIMIT 1",
        (f"-{HOLD_SECONDS} seconds",),
    ).fetchone()
    return row is not None and bool(row["recent"])


def _key(row: Row) -> tuple[str, str, int, str]:
    return (row.signal, row.source_kind, row.source_id, row.freshness)


def _sent(conn: sqlite3.Connection, row: Row) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM operator_pushes WHERE signal = ? AND source_kind = ? "
            "AND source_id = ? AND freshness = ?",
            _key(row),
        ).fetchone()
        is not None
    )


def _record(conn: sqlite3.Connection, rows: Iterable[Row]) -> None:
    with db.transaction(conn):
        conn.executemany(
            "INSERT OR IGNORE INTO operator_pushes "
            "(signal, source_kind, source_id, freshness) VALUES (?, ?, ?, ?)",
            [_key(row) for row in rows],
        )
