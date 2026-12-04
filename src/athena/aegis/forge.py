"""The landing rule: turning an authenticated forge claim into issue history.

``core/forge_events`` reads a payload; this decides what Athena does with it. The
whole feature is one sentence: **an inbound event that names an issue Athena
knows lands as an imported activity event on that issue, and one that does not is
counted.**

Everything interesting follows from *imported*:

  * Migration 0041 marks foreign history so it can never be mistaken for something
    Athena did. Every native-only mechanism excludes it — undo refuses an
    imported event, the automation scan reads the stream with ``native_only=True``,
    and the lifecycle facts (0055), claim handoffs (0058),
    assignee facts (0068), fleet metrics, the attention rollup, and the security
    refusal counters all filter on ``imported_at IS NULL`` (the scan, the rollup,
    and the counters added after the adversarial review found the guard missing
    where this docstring claimed it). Landing forge events this way inherits
    every one of those exclusions rather than re-deriving them, which is exactly
    why the rule is cheap **and** safe: a forge cannot move an issue's status,
    cannot alter a completion-cycle median, and cannot be undone into a native
    write.
  * A forge event carries **no run coordinates**. It belongs to no Athena run, so
    it can never be spliced into one's replay. ``activity.record`` enforces that
    for every imported row.

The actor is the operator who **registered the source**. A forge event has no
Athena identity behind it — the person who pushed the commit may have no account
here at all — and inventing a synthetic user would put a fictional name on the
trail. Attributing it to the operator who granted the source is the honest
reading: *you allowed this channel, and this is what came through it.*

A CI result (a workflow run or a check suite, operator specification O6) is
the one fact that is not history: it lands as the issue's newest result for
that check on that commit (``forge_check_results``), because a run reports
three times and a push starts a dozen checks. :func:`newest_ci` reads it back
for the work context, and :func:`commits_ci` for the desk's to-check row,
every commit with what the source said of it (M6). It is what the source says,
shown; nothing decides anything from it.

Key resolution is where false positives die. ``extract_keys`` returns anything
shaped like a key, including ``UTF-8`` and ``ISO-8601``; only a prefix matching a
real project, and a number matching a real issue in it, becomes a landing.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from pydantic import BaseModel, Field

from athena.core import activity, authorship, db, event_sources, forge_events

#: One verb per event kind. Distinct verbs (rather than one `forge_event`) so the
#: trail reads as English and so a filter can ask for merges without reading
#: details.
VERBS = {
    forge_events.KIND_PUSH: "forge_commit",
    forge_events.KIND_PULL_REQUEST: "forge_pull_request",
    forge_events.KIND_BRANCH: "forge_branch",
}

#: How many of a commit's checks the work context lists.
CI_LIMIT = 10
#: The combined state of a commit's checks: the first of these any check is in.
CI_PRECEDENCE = ("failure", "pending", "cancelled", "success", "neutral")
CI_MEANING = (
    "what the forge source said its CI made of the newest commit it reported "
    "for this issue (one whose branch or message names the issue): a claim by "
    "the source, not a check Athena ran, and nothing here moves or closes the "
    "issue. state is the commit's checks combined: failure if any failed, else "
    "pending if any has not finished, else cancelled, success or neutral"
)


def resolve_issue(conn: sqlite3.Connection, prefix: str, number: int) -> int | None:
    """The issue id for ``PREFIX-number``, or None.

    This is the filter that separates an issue key from a character encoding: the
    prefix must be a real project key (``projects.key`` is ``COLLATE NOCASE``) and
    the number a real ``project_seq`` within it. ``UTF-8`` resolves to nothing
    unless a project is literally keyed ``UTF``.
    """
    row = conn.execute(
        "SELECT i.id FROM issues i JOIN projects p ON p.id = i.project_id "
        "WHERE p.key = ? AND i.project_seq = ?",
        (prefix, number),
    ).fetchone()
    return row["id"] if row else None


def land_delivery(
    conn: sqlite3.Connection, *, source: dict, facts: list[forge_events.ForgeFact]
) -> dict:
    """Record every fact that names a known issue, and count the rest.

    Returns ``{"landed": [...], "matched": n, "unmatched": n}``. The whole
    delivery — every landed event and the source's counters — commits together, so
    a partially-applied delivery is not a state this can reach.

    Bounded by ``MAX_ISSUES_PER_DELIVERY``: a single payload naming thirty issues
    is a mass rename or an attempt to spray the trail, and neither should be able
    to write thirty rows. Facts past the ceiling count as unmatched, so the
    operator still sees that something arrived and did not land.
    """
    landed: list[dict] = []
    unmatched = 0
    seen: set[tuple[int, str]] = set()

    with db.transaction(conn, immediate=True):
        # The DB clock, in the same 'YYYY-MM-DD HH:MM:SS' shape portability writes
        # (core/portability stamps imported_at from datetime('now')). One format
        # for the column keeps "everything foreign that arrived in this window" a
        # single comparable query across both entry paths.
        imported_at = conn.execute("SELECT datetime('now')").fetchone()[0]
        for fact in facts:
            issue_ids = []
            for prefix, number in fact.keys:
                issue_id = resolve_issue(conn, prefix, number)
                if issue_id is not None:
                    issue_ids.append(issue_id)
            if not issue_ids:
                # Authentic, well-formed, and about nothing this workspace tracks.
                unmatched += 1
                continue
            for issue_id in issue_ids:
                # One fact naming the same issue twice (branch and title agreeing)
                # lands once.
                fingerprint = (issue_id, fact.summary)
                if fingerprint in seen:
                    continue
                if len(seen) >= forge_events.MAX_ISSUES_PER_DELIVERY:
                    unmatched += 1
                    continue
                seen.add(fingerprint)
                if fact.check is not None:
                    landed.append(
                        {
                            "issue_id": issue_id,
                            "check_id": record_check(
                                conn,
                                issue_id=issue_id,
                                source_name=source["name"],
                                check=fact.check,
                                reported_at=imported_at,
                            ),
                        }
                    )
                    continue
                detail = f"{source['name']}: {fact.summary}"
                if fact.ref:
                    detail = f"{detail} — {fact.ref}"
                event = activity.record(
                    conn,
                    actor_id=source["created_by"],
                    verb=VERBS[fact.kind],
                    target_kind="issue",
                    target_id=issue_id,
                    detail=detail[
                        : forge_events.MAX_SUMMARY_CHARS + forge_events.MAX_REF_CHARS
                    ],
                    commit=False,
                    # The whole point: foreign history, excluded from every
                    # native-only mechanism by 0041's existing guards.
                    imported_at=imported_at,
                )
                landed.append({"issue_id": issue_id, "event_id": event["id"]})
        event_sources.record_delivery(
            conn,
            source["id"],
            matched=len(landed),
            unmatched=unmatched,
            commit=False,
        )
    return {"landed": landed, "matched": len(landed), "unmatched": unmatched}


def record_check(
    conn: sqlite3.Connection,
    *,
    issue_id: int,
    source_name: str,
    check: forge_events.CheckResult,
    reported_at: str,
) -> int:
    """Keep ``check`` as the issue's result for that check on that commit, and
    return its row's id. A report the source dated earlier than the one kept
    replaces nothing (deliveries can arrive out of order); one dated the same
    replaces a pending result only. The caller owns the transaction."""
    conn.execute(
        "INSERT INTO forge_check_results "
        "(issue_id, source_name, name, sha, branch, state, url, said_at, "
        "reported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (issue_id, source_name, name, sha) DO UPDATE SET "
        "branch = excluded.branch, state = excluded.state, url = excluded.url, "
        "said_at = excluded.said_at, reported_at = excluded.reported_at "
        "WHERE excluded.said_at > forge_check_results.said_at "
        "OR (excluded.said_at = forge_check_results.said_at "
        "AND forge_check_results.state = 'pending')",
        (
            issue_id,
            source_name,
            check.name,
            check.sha,
            check.branch,
            check.state,
            check.url,
            check.said_at,
            reported_at,
        ),
    )
    return int(
        conn.execute(
            "SELECT id FROM forge_check_results WHERE issue_id = ? "
            "AND source_name = ? AND name = ? AND sha = ?",
            (issue_id, source_name, check.name, check.sha),
        ).fetchone()["id"]
    )


class CiSummaryOut(BaseModel):
    """What a forge source said its CI made of an issue's newest commit, in
    brief (operator specification O6, D86): the checks combined, the commit
    and the source. No text the forge wrote, so it names no author."""

    state: forge_events.CheckState = Field(description="the commit's checks combined")
    commit: str
    said_by: str = Field(description="the forge source that reported it")


def summary(block: dict) -> dict:
    """:class:`CiSummaryOut` of one :func:`newest_ci` block."""
    return {key: block[key] for key in ("state", "commit", "said_by")}


def combined(states: list[str]) -> str:
    """The state a commit's checks add up to (:data:`CI_PRECEDENCE`)."""
    return next(state for state in CI_PRECEDENCE if state in states)


def newest_ci(conn: sqlite3.Connection, issue_ids: list[int]) -> dict[int, dict]:
    """For each of ``issue_ids`` a forge reported CI for, its newest commit's
    checks: the commit first reported last, and every result kept for it.
    Failing checks first, then unfinished, then by name; at most
    :data:`CI_LIMIT`, with the total. An issue with none is absent. The caller
    has decided the issues are the reader's to see."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    rows = conn.execute(
        "SELECT r.issue_id, r.source_name, r.name, r.sha, r.branch, r.state, "
        "r.url, r.reported_at FROM forge_check_results r "
        "JOIN (SELECT issue_id, sha FROM forge_check_results f "
        f"WHERE f.issue_id IN ({placeholders}) AND f.id = (SELECT MAX(g.id) "
        "FROM forge_check_results g WHERE g.issue_id = f.issue_id)) n "
        "ON n.issue_id = r.issue_id AND n.sha = r.sha "
        "ORDER BY r.issue_id, r.id DESC",
        issue_ids,
    ).fetchall()
    by_issue: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        by_issue.setdefault(int(row["issue_id"]), []).append(row)
    return {issue_id: _ci_block(found) for issue_id, found in by_issue.items()}


#: How many of an issue's commits a to-check row lists, newest first (M6).
COMMITS_LIMIT = 5


def commits_ci(
    conn: sqlite3.Connection, issue_ids: list[int], *, limit: int = COMMITS_LIMIT
) -> dict[int, dict]:
    """For each of ``issue_ids`` a forge reported CI for, every commit it
    reported, newest first (the commit first reported last, as
    :func:`newest_ci` orders them): its checks combined (:func:`combined`)
    and counted by state, and the source that reported it last. At most
    ``limit``, with the total; an issue with none is absent. Like
    :class:`CiSummaryOut` it holds no text the forge wrote (D86): the checks'
    names and links are the work context's. One grouped read of these issues'
    own results, by their key. The caller has decided the issues are the
    reader's to see."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    counts = ", ".join(f"SUM(state = '{state}') AS {state}" for state in CI_PRECEDENCE)
    rows = conn.execute(
        f"SELECT g.issue_id, g.sha, {', '.join(f'g.{s}' for s in CI_PRECEDENCE)}, "
        "r.source_name FROM (SELECT issue_id, sha, MAX(id) AS newest, "
        f"{counts} FROM forge_check_results WHERE issue_id IN ({placeholders}) "
        "GROUP BY issue_id, sha) g JOIN forge_check_results r ON r.id = g.newest "
        "ORDER BY g.issue_id, g.newest DESC",
        issue_ids,
    ).fetchall()
    by_issue: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        by_issue.setdefault(int(row["issue_id"]), []).append(row)
    found: dict[int, dict] = {}
    for issue_id, commits in by_issue.items():
        items = []
        for row in commits[:limit]:
            checks = {state: int(row[state]) for state in CI_PRECEDENCE if row[state]}
            items.append(
                {
                    "commit": row["sha"],
                    "state": combined(list(checks)),
                    "checks": checks,
                    "said_by": row["source_name"],
                }
            )
        found[issue_id] = {
            "items": items,
            "total": len(commits),
            "clipped": len(commits) > limit,
        }
    return found


def _ci_block(rows: list[sqlite3.Row]) -> dict[str, Any]:
    newest = rows[0]
    ordered = sorted(
        rows, key=lambda row: (CI_PRECEDENCE.index(row["state"]), row["name"])
    )
    return {
        "state": combined([row["state"] for row in rows]),
        "commit": newest["sha"],
        "branch": newest["branch"],
        "said_by": newest["source_name"],
        "checks": {
            "items": [
                {
                    "name": row["name"],
                    "state": row["state"],
                    "url": row["url"],
                    "reported_at": row["reported_at"],
                    # A forge wrote it, no account here: data (A10).
                    authorship.KEY: None,
                }
                for row in ordered[:CI_LIMIT]
            ],
            "total": len(rows),
            "clipped": len(rows) > CI_LIMIT,
        },
        "meaning": CI_MEANING,
        authorship.KEY: None,
    }
