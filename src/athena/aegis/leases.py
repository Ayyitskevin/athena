"""Data access for issue leases — the delegation claim/lease protocol.

A lease is the exclusive "an agent is actively working this issue right now" token: at
most one per issue (the ``issue_leases`` PRIMARY KEY guarantees it). It is deliberately
NOT the assignee (the accountable owner) nor the contributor set (everyone the issue was
delegated to) — it is the thing that stops two delegated agents from silently pulling the
same work. A lease carries an expiry, so "active" is a pure function of the clock: a
crashed holder's lease simply expires and the work becomes reclaimable, with no background
sweeper. The first read that observes the lapse records it once per generation
(``lease_lapse_commands``, C4); recording releases nothing.

The clock is the app's one clock (``core/clock.py``, G6): every comparison and
every stamp below binds its time from it, never from SQLite's ``datetime('now')``.
A reader that takes ``now`` defaults to it.

All lease SQL lives here; the conflict/eligibility rules and audit events live in
aegis/lease_commands.py, the same split every other Aegis write uses (data layer owns the
row, the command owns the policy + event).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
import json
import re
import secrets
import sqlite3
from typing import TypeGuard

from athena import config
from athena.aegis import statuses
from athena.core import access, clock, coordination_roots

# A claim lasts this long by default before it must be renewed (re-claimed). Long enough
# for a real work session, short enough that an abandoned claim frees the work within the
# hour. Callers may pass their own window up to the max.
DEFAULT_LEASE_SECONDS = 1800  # 30 minutes
MIN_LEASE_SECONDS = 60
MAX_LEASE_SECONDS = 86_400  # 24 hours
GENERATION_HEX_CHARS = 32

#: The two bases a nonempty fence is compared on (decision D5). With a root
#: catalog, a fence bound to one of its roots is compared within that root's
#: tree ("same root"; the lease's ``path_fence`` is ``rooted``). With no
#: catalog, every readable fence sits under one implicit root and is compared
#: as written; the lease's ``path_fence`` carries this same phrase.
BASIS_ROOTED = "same root"
BASIS_LEXICAL = "lexical, root unknown"


def fence_basis() -> dict:
    """How this instance compares declared paths: the basis alone (D5).

    It shows whether a root catalog is configured, which D5 accepts. Nothing of
    the catalog itself is disclosed: no digest, root key or entry. A selector
    comes from the operator through the qualification workflow
    (docs/ACTIVE_WORK.md)."""
    if config.LEASE_ROOT_CATALOG is None:
        return {"basis": BASIS_LEXICAL}
    return {"basis": BASIS_ROOTED}


def is_valid_generation(value: object) -> TypeGuard[str]:
    """Whether value is one canonical opaque lease-generation token."""
    return (
        isinstance(value, str)
        and len(value) == GENERATION_HEX_CHARS
        and all(char in "0123456789abcdef" for char in value)
    )


#: The lease projection, with the clock supplied as a PARAMETER rather than
#: ``datetime('now')``, so every read derives ``active`` from one stamp of the
#: app's clock, or from the caller's injected one: the one the desk already
#: uses for its other lanes. Callers append their own WHERE/ORDER/LIMIT and
#: pass the stamp first.
_HELD_SELECT = (
    "SELECT l.issue_id, l.holder_id, u.name AS holder_name, "
    "l.claimed_at, l.expires_at, l.generation, l.declared_paths, l.coordination_root, "
    "(l.expires_at > ?) AS active "
    "FROM issue_leases l JOIN users u ON u.id = l.holder_id "
)


def _clock_stamp(now: datetime | None) -> str:
    """The comparison stamp in the storage format ``expires_at`` uses."""
    return (now or clock.now()).strftime("%Y-%m-%d %H:%M:%S")


_COLUMN_REF = re.compile(r"[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*")


def live_lease_sql(issue_ref: str) -> str:
    """SQL: someone holds a live lease on the outer issue ``issue_ref`` (a column
    reference such as ``i.id``, checked as one). Takes ONE bound parameter, the
    clock stamp in storage format, so it is the same "active" verdict every
    reader here derives: ``expires_at`` strictly after now. A lapsed row is not
    live, and reading never touches it."""
    if not _COLUMN_REF.fullmatch(issue_ref):
        raise ValueError(f"not a column reference: {issue_ref!r}")
    return (
        "EXISTS (SELECT 1 FROM issue_leases qlz "
        f"WHERE qlz.issue_id = {issue_ref} AND qlz.expires_at > ?)"
    )


def live_holders(
    conn: sqlite3.Connection,
    issue_ids: Iterable[int],
    *,
    now: datetime | None = None,
) -> dict[int, dict]:
    """Who holds a live lease on each of ``issue_ids``, for a view that shows
    many issues at once (U2): ``{issue_id: {holder_id, holder_name,
    holder_is_agent, expires_at}}``. An issue with no lease, or one that has
    lapsed, is absent. Reading never touches a lapsed row."""
    ids = list(issue_ids)
    stamp = _clock_stamp(now)
    found: dict[int, dict] = {}
    for start in range(0, len(ids), _HOLDER_BATCH):
        batch = ids[start : start + _HOLDER_BATCH]
        rows = conn.execute(
            "SELECT l.issue_id, l.holder_id, u.name AS holder_name, "
            "u.is_agent AS holder_is_agent, l.expires_at "
            "FROM issue_leases l JOIN users u ON u.id = l.holder_id "
            f"WHERE l.issue_id IN ({', '.join('?' * len(batch))}) "
            "AND l.expires_at > ?",
            (*batch, stamp),
        ).fetchall()
        for row in rows:
            found[int(row["issue_id"])] = {
                "holder_id": int(row["holder_id"]),
                "holder_name": row["holder_name"],
                "holder_is_agent": bool(row["holder_is_agent"]),
                "expires_at": row["expires_at"],
            }
    return found


# Bound parameters per statement stay well under SQLite's limit.
_HOLDER_BATCH = 500


def clock_stamp(now: datetime | None) -> str:
    """The comparison stamp for :func:`live_lease_sql`, in ``expires_at``'s format."""
    return _clock_stamp(now)


def _parse_declared_paths(raw: object) -> list[str] | None:
    """None is unreadable stored state, never an intentional empty fence."""
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(parsed, list):
            return None
        return coordination_roots.normalize_declared_paths(parsed)
    except (ValueError, RecursionError):
        return None


def _row_to_lease(row: sqlite3.Row) -> dict:
    lease = dict(row)
    lease["active"] = bool(lease["active"])  # SQLite returns 0/1 for the comparison
    paths = _parse_declared_paths(lease.get("declared_paths"))
    lease["declared_paths"] = paths if paths is not None else []
    lease["coordination_root"] = coordination_roots.read_binding(
        lease.get("coordination_root"), lease["generation"], config.LEASE_ROOT_CATALOG
    )
    lease["path_fence"] = (
        "issue_only"
        if paths == []
        else "unresolved"
        if paths is None
        else "rooted"
        if lease["coordination_root"] is not None
        else BASIS_LEXICAL
        if config.LEASE_ROOT_CATALOG is None
        else "unresolved"
    )
    return lease


def live_leases_at(
    conn: sqlite3.Connection, *, now: datetime | None = None
) -> list[dict]:
    """Every lease the clock still says is live at ``now``, decoded exactly as
    every other reader decodes it (normalised ``declared_paths``, the verified
    ``coordination_root`` binding, ``path_fence``). Read-only."""
    rows = conn.execute(
        _HELD_SELECT + "WHERE l.expires_at > ? ORDER BY l.issue_id",
        (_clock_stamp(now), _clock_stamp(now)),
    ).fetchall()
    return [_row_to_lease(row) for row in rows]


def get_lease(
    conn: sqlite3.Connection, issue_id: int, *, now: datetime | None = None
) -> dict | None:
    """The issue's lease row (with the holder's name and a computed ``active`` flag), or
    None if it was never claimed. A row whose ``active`` is False is an EXPIRED lease —
    still present until the next claim overwrites it, but no longer holding the issue.

    ``now`` is the caller's clock read, so a packet that also counts the seconds
    to expiry derives both from one instant; omitted, the app's clock decides."""
    row = conn.execute(
        f"{_HELD_SELECT}WHERE l.issue_id = ?", (_clock_stamp(now), issue_id)
    ).fetchone()
    return _row_to_lease(row) if row is not None else None


def leases_held_by(
    conn: sqlite3.Connection,
    *,
    holder_id: int,
    limit: int = 20,
    now: datetime | None = None,
) -> list[dict]:
    """One holder's leases, most recently acquired/renewed first — "what do I hold?".

    The self-read twin of ``get_lease``: that answers "who holds this issue",
    this answers "which issues do I hold". Both derive ``active`` from
    ``expires_at`` against the clock rather than a stored flag, so an expired
    lease reads as expired the instant it lapses without anything having run.
    ``now`` is injectable for the same reason the worker staleness clock is.

    EXPIRED ROWS ARE INCLUDED on purpose. A holder whose lease just lapsed
    still needs to see it — that is the fact they must act on (renew, or accept
    it is gone) — and hiding it would make a silent loss look like work that
    never existed. The ``active`` flag is the caller's to read.
    """
    bounded = max(1, min(int(limit), 100))
    stamp = _clock_stamp(now)
    rows = conn.execute(
        "SELECT l.issue_id, l.holder_id, u.name AS holder_name, "
        "l.claimed_at, l.expires_at, l.generation, l.declared_paths, l.coordination_root, "
        "(l.expires_at > ?) AS active "
        "FROM issue_leases l JOIN users u ON u.id = l.holder_id "
        "WHERE l.holder_id = ? ORDER BY l.claimed_at DESC, l.issue_id DESC LIMIT ?",
        (stamp, holder_id, bounded),
    ).fetchall()
    return [_row_to_lease(row) for row in rows]


def list_active_leases(
    conn: sqlite3.Connection, *, except_issue_id: int | None = None
) -> list[dict]:
    """Every currently active lease, optionally excluding one issue.

    Used to fence declared paths across issues. ``active`` is the clock, same as
    ``get_lease``. Ordered by issue id, so a fence refusal names the same lease
    every time.
    """
    stamp = _clock_stamp(None)
    sql = f"{_HELD_SELECT}WHERE l.expires_at > ?"
    params: list[object] = [stamp, stamp]
    if except_issue_id is not None:
        sql += " AND l.issue_id != ?"
        params.append(except_issue_id)
    sql += " ORDER BY l.issue_id"
    return [_row_to_lease(row) for row in conn.execute(sql, params).fetchall()]


def active_leases_held_by(
    conn: sqlite3.Connection,
    *,
    holder_id: int,
    limit: int = 20,
    now: datetime | None = None,
) -> list[dict]:
    """One holder's leases that are STILL LIVE by the clock — "what am I holding
    right now?", most recently claimed first.

    The strict half of ``leases_held_by``. That reader deliberately includes
    expired rows and hands the caller an ``active`` flag to sort out; this one
    answers the narrower question a caller has when the word "held" has to be
    true — a row here is a possession no one else can take. ``active`` is still
    returned (always True) so the projection stays identical to the other holder
    reads rather than a special shape callers have to branch on.
    """
    bounded = max(1, min(int(limit), 100))
    stamp = _clock_stamp(now)
    rows = conn.execute(
        _HELD_SELECT + "WHERE l.holder_id = ? AND l.expires_at > ? "
        "ORDER BY l.claimed_at DESC, l.issue_id DESC LIMIT ?",
        (stamp, holder_id, stamp, bounded),
    ).fetchall()
    return [_row_to_lease(row) for row in rows]


def count_active_leases_held_by(
    conn: sqlite3.Connection,
    *,
    holder_id: int,
    now: datetime | None = None,
) -> int:
    """How many leases this holder still holds by the clock, so a clipped list
    can say so. Takes the same injectable ``now`` as the list read: a total
    counted against a different instant than the items it bounds is a total that
    can disagree with its own list."""
    stamp = _clock_stamp(now)
    return int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM issue_leases "
            "WHERE holder_id = ? AND expires_at > ?",
            (holder_id, stamp),
        ).fetchone()["n"]
    )


def ended_issues(conn: sqlite3.Connection, issue_ids: list[int]) -> dict[int, str]:
    """Which of these issues are ``closed`` (in a done category) or ``archived``
    now, and which of the two: a lease outlives both, and its holder has nothing
    left to go on with."""
    if not issue_ids:
        return {}
    marks = ",".join("?" for _ in issue_ids)
    rows = conn.execute(
        f"SELECT i.id, ({statuses.exact_category_sql('i')}) IS 'done' AS closed, "
        f"i.archived_at FROM issues i WHERE i.id IN ({marks})",
        issue_ids,
    )
    return {
        int(row["id"]): "closed" if row["closed"] else "archived"
        for row in rows
        if row["closed"] or row["archived_at"] is not None
    }


def lapsed_leases_held_by(
    conn: sqlite3.Connection,
    *,
    holder_id: int,
    limit: int = 20,
    now: datetime | None = None,
) -> tuple[list[dict], int]:
    """This holder's EXPIRED rows on existing issues, newest claim first,
    with the count before clipping and each issue's current done-category flag.

    A lease row outlives its window: nothing sweeps it, and only the next
    acquisition or the holder's own release removes it. So "the clock released
    this and nobody took it back" is a real fact its last holder has to act on —
    renew it, or clear it — and it belongs on a surface that says so, not folded
    in among the leases they actually hold.

    Finishing an issue does not settle its lease row. Include done issues so
    the holder can deliberately release their own residual row; this read
    neither settles it nor changes who may do so. The status owner derives
    ``issue_done``; a missing original is never replaced or invented.
    """
    bounded = max(1, min(int(limit), 100))
    stamp = _clock_stamp(now)
    # Count narrow keys in the same snapshot as the page. A missing issue
    # must be excluded before LIMIT so it cannot displace an eligible lease.
    rows = conn.execute(
        f"""
        WITH page AS (
            SELECT l.issue_id, COUNT(*) OVER () AS total
            FROM issue_leases l
            JOIN issues i ON i.id = l.issue_id
            WHERE l.holder_id = ? AND l.expires_at <= ?
            ORDER BY l.claimed_at DESC, l.issue_id DESC
            LIMIT ?
        )
        SELECT held.*, page.total, ({statuses.exact_category_sql("i")}) IS 'done' AS issue_done
        FROM page
        JOIN ({_HELD_SELECT}) held ON held.issue_id = page.issue_id
        JOIN issues i ON i.id = page.issue_id
        ORDER BY held.claimed_at DESC, held.issue_id DESC
        """,
        (holder_id, stamp, bounded, stamp),
    ).fetchall()
    lapsed = []
    for row in rows:
        lease = _row_to_lease(row)
        del lease["total"]
        lease["issue_done"] = bool(lease["issue_done"])
        lapsed.append(lease)
    return lapsed, rows[0]["total"] if rows else 0


#: The verb that records a lapse (C4, D11). One event per lease generation; the
#: command in ``lease_lapse_commands`` is its only writer.
LAPSE_VERB = "lease_lapsed"
#: ``generation <32 hex>;``: the fixed prefix of a lapse event's detail. The
#: once-per-generation check compares this exact prefix, delimiter included.
_LAPSE_DETAIL_PREFIX_CHARS = len("generation ") + GENERATION_HEX_CHARS + 1


def unrecorded_lapses(
    conn: sqlite3.Connection,
    *,
    viewer: dict,
    accountable_id: int | None,
    now: datetime | None = None,
    limit: int = 20,
    issue_id: int | None = None,
    generation: str | None = None,
) -> list[dict]:
    """Expired, unsettled leases no native ``lease_lapsed`` event records yet,
    on open issues ``viewer`` may see. Read-only, oldest expiry first.

    Unsettled means the row is still there: completing, yielding, declining or
    releasing deletes it, and a new acquisition replaces it with a new
    generation. Done and archived issues are left out: a lease that outlives the
    work it fenced strands nothing (its holder may still clear the row). An
    imported row with the verb is foreign history and does not count as this
    instance having recorded the lapse.

    ``accountable_id`` narrows the scan to leases that account answers for: it
    is the issue's assignee, or it delegated the issue to the holder (the
    holder's ``issue_contributors.added_by``). ``issue_id`` and ``generation``
    narrow it to one possession, for the command's re-check under its writer
    lock. Each row carries what the event and its notifications need: the
    holder, the expiry, the project, the assignee and the delegating account.
    """
    bounded = max(1, min(int(limit), 100))
    visible, visible_params = access.project_visibility_clause(viewer, alias="p")
    clauses = [
        "l.expires_at <= ?",
        "i.archived_at IS NULL",
        f"({statuses.exact_category_sql('i')}) IS NOT 'done'",
        f"(i.project_id IS NULL OR ({visible}))",
        "NOT EXISTS (SELECT 1 FROM activity a "
        "WHERE a.target_kind = 'issue' AND a.target_id = l.issue_id "
        "AND a.verb = ? AND a.imported_at IS NULL "
        "AND substr(a.detail, 1, ?) = 'generation ' || l.generation || ';')",
    ]
    params: list[object] = [
        _clock_stamp(now),
        *visible_params,
        LAPSE_VERB,
        _LAPSE_DETAIL_PREFIX_CHARS,
    ]
    if accountable_id is not None:
        clauses.append(
            "(i.assignee_id = ? OR EXISTS (SELECT 1 FROM issue_contributors c "
            "WHERE c.issue_id = l.issue_id AND c.user_id = l.holder_id "
            "AND c.added_by = ?))"
        )
        params.extend([accountable_id, accountable_id])
    if issue_id is not None:
        clauses.append("l.issue_id = ?")
        params.append(issue_id)
    if generation is not None:
        clauses.append("l.generation = ?")
        params.append(generation)
    rows = conn.execute(
        "SELECT l.issue_id, l.generation, l.holder_id, u.name AS holder_name, "
        "l.expires_at, i.project_id, i.assignee_id, "
        "(SELECT c.added_by FROM issue_contributors c WHERE c.issue_id = l.issue_id "
        "AND c.user_id = l.holder_id) AS delegated_by "
        # CROSS JOIN pins the order: start from the leases, which are few, and
        # reach each issue by its key. Left to itself the planner starts from
        # every unarchived issue, and the event feed runs this on each read.
        "FROM issue_leases l "
        "CROSS JOIN issues i ON i.id = l.issue_id "
        "CROSS JOIN users u ON u.id = l.holder_id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY l.expires_at, l.issue_id LIMIT ?",
        [*params, bounded],
    ).fetchall()
    return [dict(row) for row in rows]


def upsert_lease(
    conn: sqlite3.Connection,
    issue_id: int,
    holder_id: int,
    lease_seconds: int,
    generation: str | None = None,
    declared_paths: list[str] | None = None,
    coordination_root: dict | None = None,
    *,
    preserve_coordination_root: bool = False,
    preserve_declared_paths: bool = False,
    commit: bool,
) -> dict:
    """Acquire or renew the lease with one opaque possession generation.

    A fresh acquisition omits ``generation`` and receives a newly minted value. An
    active same-holder renewal supplies its current generation so the epoch remains
    stable. The command owns that mode decision under the same writer transaction.
    This function performs the unconditional upsert once those checks pass.

    Set ``holder_id``, a ``claimed_at`` of now and an ``expires_at`` of now +
    ``lease_seconds``, both from one read of the app's clock, replacing
    any existing row (the PRIMARY KEY makes this one lease).
    The CONFLICT check — refusing to steal another holder's ACTIVE lease — is the
    command's job, run under the same write lock; this is the unconditional write it
    performs once that check passes. ``commit=False`` folds it into the command's
    transaction with the audit event. Returns the fresh lease.

    Preservation flags are command-selected only for active renewal; they keep
    omitted raw bytes, including unreadable historical state, without repair.
    Fresh acquisition leaves both flags false and replaces the whole fence."""
    lease_generation = secrets.token_hex(16) if generation is None else generation
    if not is_valid_generation(lease_generation):
        raise ValueError("invalid issue lease generation")
    paths_json = json.dumps(list(declared_paths or []))
    claimed = clock.now()
    conn.execute(
        "INSERT INTO issue_leases "
        "(issue_id, holder_id, claimed_at, expires_at, generation, declared_paths, coordination_root) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(issue_id) DO UPDATE SET "
        "holder_id = excluded.holder_id, claimed_at = excluded.claimed_at, "
        "expires_at = excluded.expires_at, generation = excluded.generation, "
        "declared_paths = CASE WHEN ? THEN issue_leases.declared_paths "
        "ELSE excluded.declared_paths END, coordination_root = "
        "CASE WHEN ? THEN issue_leases.coordination_root ELSE excluded.coordination_root END",
        (
            issue_id,
            holder_id,
            _clock_stamp(claimed),
            _clock_stamp(claimed + timedelta(seconds=lease_seconds)),
            lease_generation,
            paths_json,
            coordination_roots.encode_binding(coordination_root, lease_generation),
            preserve_declared_paths,
            preserve_coordination_root,
        ),
    )
    if commit:
        conn.commit()
    lease = get_lease(conn, issue_id, now=claimed)
    assert lease is not None
    return lease


def delete_lease(
    conn: sqlite3.Connection,
    issue_id: int,
    generation: str,
    *,
    commit: bool,
) -> bool:
    """Release exactly one lease possession.

    Returns True if the generation-matched row was removed, False if the current row
    belongs to another epoch or is absent. ``commit=False`` folds the fenced release
    into the command's transaction with its event.
    """
    cur = conn.execute(
        "DELETE FROM issue_leases WHERE issue_id = ? AND generation = ?",
        (issue_id, generation),
    )
    if commit:
        conn.commit()
    return cur.rowcount > 0
