"""The ready queue: what this actor could claim right now, in the order to take it.

An issue is READY for an actor when every one of these holds:

1. **visible** to the actor (the same project-visibility rule as every list);
2. its status **category is to-do or doing** (and it is not archived);
3. **no live lease** on it, by the lease clock — a lapsed lease does not count,
   and the row is shown as the previous holder, never cleared (K1);
4. **no open blocker**: no ``blocks`` edge from an issue that is not done, by the
   open-blocker read's own rule (:func:`dependencies.open_blocker_exists_sql`).
   A blocker the actor cannot see still blocks, and is not disclosed;
5. the actor **may claim it** under the claim command's policy
   (:func:`lease_commands.claimant_is_eligible`: assignee, delegated contributor,
   or admin), so the queue never offers work a claim would refuse;
6. it is **not awaiting an answer** (decision record
   ``docs/decisions/2026-11-22-ready-rule-awaiting-decision.md``). Take the
   issue's newest native settlement: a ``claim_completed`` or ``claim_yielded``
   event. If that settlement is a ``needs_input`` yield, the issue is not ready
   for ANY account; if it is a completion, it is not ready for the account that
   completed it. Either lifts once an *answer* is newer than the settlement: a
   comment, status change, assignment change or claim on the issue, native, by
   an account other than the settler and not the Automation actor. Yields for
   ``blocked`` or ``capacity`` exclude nobody. Direct ``claim_issue`` ignores
   this rule (and its claim is itself an answer). A pending review request
   also answers a completion, for the account it names and nobody else
   (decision record ``docs/decisions/2026-11-22-review-request-answers.md``):
   the issue's newest request names the completer, was made by another account
   after the completion, is native, and asks about the source's current
   candidate, with both of its events visible to the completer. It lifts no
   ``needs_input`` hold and changes no blocker;
7. it has not **gone quiet** (:func:`quiet_sql`): something was recorded on it,
   or on an issue that blocks it, in the last ``ATHENA_READY_QUIET_DAYS`` days.
   Old open issues are mostly finished or no longer wanted, nothing recorded
   tells which, and almost nobody takes one (docs/plans/READY_QUIET_SPEC.md).
   Any act by anyone offers it again; direct ``claim_issue`` ignores this rule.

Order: delegated to me first, then priority (urgent first), then age (oldest
first), then id. One definition serves three surfaces: the ``is:ready`` query
atom, the desk's bounded ``work.ready`` lane (and ``GET /desk/ready``), and the
MCP ``claim_next_ready`` tool, which claims through the existing claim command.
The issues rules 6 and 7 alone keep out are listed by
:func:`build_not_offered`, so the desk can say what is waiting and why. Two more lanes say what else waits
(habit E4.3, E5.1): :func:`build_blocked` lists the actor's own issues that rule
4 alone keeps out, with the blockers it may see, and :func:`build_to_check` is
rule 6 from the other side, the work another account completed and left open
for this actor to check.

Ready is a read at one instant, not a reservation: two actors can see the same
item, and the claim command's own interlock decides who gets it.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
import json
import sqlite3

from athena import config
from athena.aegis import (
    claim_handoffs,
    comments,
    dependencies,
    forge,
    issue_etags,
    issues,
    lease_commands,
    leases,
    statuses,
    work_order,
)
from athena.aegis.issue_commands import AUTOMATION_ACTOR_EMAIL
from athena.core import access, authorship, clock, db, identity, next_call
from athena.core.ids import MAX_SQLITE_INTEGER

SCHEMA = "athena.ready_queue.v1"

#: The desk lane's size, and the REST read's default.
READY_LIMIT = 20
MAX_READY_LIMIT = 50

#: How much of an issue's body each ready item opens with at least (M1, D89):
#: about this many characters, cut at a line. Operators write "ask me before
#: you build" in an issue's opening lines; a seat that saw titles alone learned
#: an issue wanted the operator only when it reached the issue, a round later.
OPENING_CHARS = 300
#: What the openings of one lane share (D96), and the most one of them takes.
#: A full lane (READY_LIMIT issues at OPENING_CHARS each) is 6,000 characters;
#: a short queue shares half of that, so its bodies arrive whole when they are
#: short. In the measured runs the issues ran 268 to 698 characters and each
#: seat had four queued: the 300-character openings cut seven of the eight,
#: and a seat read three to six of them with get_issue before it asked or
#: claimed anything.
OPENINGS_BUDGET = 3_000
OPENING_MAX = 1_000

#: What the ready lane means, and what the lane of work it holds back means.
#: The answer glossary (aegis/answer_glossary.py) serves both once; a lean desk
#: omits them.
READY_MEANING = (
    "issues you could claim now, in claim order (delegated to you, then "
    "priority, then oldest): visible, to-do or doing, no live lease, no "
    "blocker that is not done (a blocker you cannot see still blocks), "
    "you are the assignee, a delegated contributor or an admin, and not "
    "awaiting an answer or gone quiet (the desk's not_offered says why). `total` counts "
    "the same rule before `limit` and is what claim_next_ready can serve. "
    "Each item's `opening` is the start of the issue's body, in its author's "
    "words: whole when the lane's openings fit 3,000 characters together "
    "(1,000 at most each), else cut at a line, never below about 300 "
    "characters; `clipped` says there is more and `next` reads the rest. "
    "`issue_etag` is the If-Match a direct "
    "claim_issue takes, as get_issue's `_etag`. What an issue needs from the "
    "operator, ask before you build: claim_issue with that tag, then "
    "yield_claim with the question. "
    "A read, not a reservation: the claim command decides between two "
    "claimants."
)
NOT_OFFERED_MEANING = (
    "issues claim_next_ready will not offer you yet, though every other "
    "ready rule holds. awaiting_answer: the newest settlement is a "
    "needs_input yield, offered to no account; completed_by_you: you "
    "completed it, not offered back to you. Either lifts when another "
    "account (not Automation) comments, changes its status or assignment, "
    "or claims it; completed_by_you also when another account requests "
    "your review on it. gone_quiet: nothing has happened on it for "
    "ATHENA_READY_QUIET_DAYS, so it may be finished or no longer wanted; quiet_total "
    "counts these and search_work's is:quiet lists them all. Check it: close "
    "it, or comment that it is still wanted, which offers it again. claim_issue still works directly."
)

#: How many rows each of the two waiting lanes names; its total says the rest.
BLOCKED_LIMIT = 5
TO_CHECK_LIMIT = 5
BLOCKED_MEANING = (
    "open issues you are assigned or delegated that claim_next_ready does not "
    "offer because a blocker is not done. blocked_by lists the open blockers "
    "you may see; hidden_blockers counts the rest, which block all the same. "
    "Nothing is asked of you: wait for the blocker (wait_for_events with kind "
    "issue and target), or do other work."
)
#: What the desk's To check rows carry of their issue's body, their report,
#: their completer's note and their commits together, in characters of compact
#: JSON (M6 of docs/plans/archive/MEASURED_SPEC.md). Each row shown has an equal
#: share, so five rows fit the MCP desk's 16,000 characters beside the other
#: lanes, and a lone row may be as long as a whole report the claim command
#: accepts.
TO_CHECK_DETAIL_CHARS = 8_000
#: How many of the reader's own comments a to-check row shows (P1).
TO_CHECK_YOURS_LIMIT = 3
TO_CHECK_MEANING = (
    "issues you answer for (you created or are assigned the issue or its "
    "parent, or delegated it) on which another account completed its claim, "
    "with nothing done to it since by anyone who answers for it: another "
    "account's check comment leaves it here. Nothing closes an issue for you: "
    "check each against what it asked for, then close it or comment what is "
    "missing. Either takes it off, and a comment offers it back to whoever "
    "completed it. A row marked closed was closed by its completer, which is "
    "not a check: it stays 7 days unless one of you comments that it is "
    "checked or reopens it with what is missing. Each row carries what its "
    "check reads, so a row that is not clipped needs no other read: "
    "issue.body, what the issue asked; report, the completion report as its "
    "completer wrote it (results with their states, evidence, verdict, "
    "findings, unfinished, uncertainty; not usage); note, the newest comment "
    "its completer wrote on it; yours, your own newest "
    f"{TO_CHECK_YOURS_LIMIT} comments on it, newest first (what you answered, "
    "approved or changed, which the work is checked against too); "
    "more_comments, how many comments on it the row does not show (0: the row "
    "shows the whole thread); and ci_commits, every commit a forge source "
    "reported CI for, newest first, each with its checks combined and counted "
    "by state, and its source. ci is the newest of them in brief; the work "
    f"context lists its checks. The rows share {TO_CHECK_DETAIL_CHARS:,} "
    "characters of these, a row that needs less than an equal share leaving "
    "the rest to the others; a row over its share is cut (its body down to "
    "issue.success_criteria when it has that part; a cut text ends in an "
    "ellipsis, a list keeps its first items) and says clipped, with next "
    "naming get_issue_work_context, which reads it whole."
)
#: How long a completion its completer closed stays to check (D85): long
#: enough for a weekly look, and bounded, since a closed issue its checker is
#: content with has nothing that takes it off but a comment.
TO_CHECK_CLOSED_WINDOW = timedelta(days=7)
#: How many answered completions the checked lane shows (P2).
CHECKED_LIMIT = 10
#: How much of an answering comment a checked row quotes.
CHECKED_SAID_CHARS = 120
CHECKED_MEANING = (
    "the other side of to_check: completions on issues you answer for, from "
    "the last 7 days, that you or another account who answers for them has "
    "answered since, the newest answer first. Each row names the issue, who "
    "completed it and when, closed when it is, and its answer: by, at, how "
    "(commented, changed_status, assigned, unassigned or claimed) and text, "
    "a comment's opening words (with its comment_id) or the act's own words, "
    "such as a status change. Nothing waits on you here: it says what was "
    "checked or sent back, so a thread need not be opened to find that out. "
    "Read-only."
)
#: Who answers a completion for ``build_to_check``: the act ``rqa`` is by the
#: issue's or its parent's creator or assignee, or by the account that
#: delegated the issue to its completer (``tc``). Over the query's aliases
#: ``i``, ``tp`` and ``tc``; the same accounts ``accountable.checkers`` names.
ANSWERS_FOR_SQL = (
    "rqa.actor_id IN (i.created_by, i.assignee_id, tp.created_by, tp.assignee_id) "
    "OR EXISTS (SELECT 1 FROM issue_contributors rqd WHERE rqd.issue_id = i.id "
    "AND rqd.user_id = tc.actor_id AND rqd.added_by = rqa.actor_id)"
)

_READY_CATEGORIES = ("todo", "doing")

#: The acts that settle a possession (rule 6). Only the newest one counts.
SETTLEMENT_VERBS = ("claim_completed", "claim_yielded")
#: The acts by another account that answer a settlement (rule 6). Comment
#: edits, labels, links and lease renewals are deliberately not answers.
ANSWER_VERBS = ("commented", "changed_status", "assigned", "unassigned", "claimed")

#: Why rule 6 or 7 keeps an issue out of an actor's ready lane.
AWAITING_ANSWER = "awaiting_answer"  # a needs_input yield nobody else has answered
COMPLETED_BY_YOU = "completed_by_you"  # your completion, with nothing newer by others
GONE_QUIET = "gone_quiet"  # nothing recorded on it for READY_QUIET_DAYS (rule 7)

_SETTLEMENT_LIST = ", ".join(f"'{verb}'" for verb in SETTLEMENT_VERBS)
_ANSWER_LIST = ", ".join(f"'{verb}'" for verb in ANSWER_VERBS)


class ReadyQueueError(ValueError):
    """The ready rule cannot be evaluated for this caller (no actor)."""


def _now(now: datetime | None) -> datetime:
    current = clock.now() if now is None else now
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(UTC)


def awaiting_answer_sql(conn: sqlite3.Connection, actor: dict) -> tuple[str, list]:
    """Rule 6's exclusion, true when the issue (alias ``i``) awaits an answer
    that ``actor`` may not supply by picking the work up again.

    One correlated read per candidate, both over ``idx_activity_target``
    (target_kind, target_id, id): the newest native settlement by walking the
    issue's own events newest first, then any answer after it by a range scan
    above that id. Imported rows never settle and never answer (``imported_at
    IS NULL`` on both reads); the Automation actor is recognised exactly as the
    commands recognise it (its fixed email on an agent account) and never
    answers. Ordering is by activity id, never by timestamp, so two events in
    the same second cannot tie.

    A completion is also answered by a pending review request naming the
    completer (D16), read from ``issue_review_requests`` rather than as an
    answer verb: the ``review_requested`` event does not carry whom it names,
    and an answer verb would lift a ``needs_input`` hold and answer for every
    account. The request is the issue's newest, names the completer, its event
    is native, newer than the completion and by another account, and it asks
    about the source issue's current candidate; its request and candidate
    events pass the completer's event visibility, as the desk's
    ``asks.review_requests`` lane requires, so a request the completer cannot
    see answers nothing."""
    request_gate, request_params = access.event_visibility_clause(
        conn, actor, alias="rqe"
    )
    candidate_gate, candidate_params = access.event_visibility_clause(
        conn, actor, alias="rqk"
    )
    answered, answered_params = answered_sql(
        issue_ref="i.id", after_ref="rqw.id", settler_ref="rqw.actor_id"
    )
    sql = (
        "EXISTS (SELECT 1 FROM activity rqw WHERE rqw.id = ("
        "SELECT rqs.id FROM activity rqs "
        "WHERE rqs.target_kind = 'issue' AND rqs.target_id = i.id "
        f"AND rqs.verb IN ({_SETTLEMENT_LIST}) AND rqs.imported_at IS NULL "
        "ORDER BY rqs.id DESC LIMIT 1) "
        "AND CASE WHEN rqw.verb = 'claim_completed' THEN rqw.actor_id = ? "
        "AND NOT EXISTS (SELECT 1 FROM issue_review_requests rqr "
        "JOIN activity rqe ON rqe.id = rqr.request_event_id "
        "JOIN issue_review_candidates rqc ON rqc.id = rqr.candidate_id "
        "JOIN activity rqk ON rqk.id = rqc.completion_event_id "
        "WHERE rqr.review_issue_id = i.id AND rqr.id = (SELECT MAX(rqm.id) "
        "FROM issue_review_requests rqm WHERE rqm.review_issue_id = i.id) "
        "AND rqr.reviewer_id = rqw.actor_id AND rqr.request_event_id > rqw.id "
        "AND rqe.imported_at IS NULL AND rqe.visibility_restricted = 0 "
        "AND rqe.actor_id != rqw.actor_id "
        "AND rqk.imported_at IS NULL AND rqk.visibility_restricted = 0 "
        "AND rqc.id = (SELECT MAX(rql.id) FROM issue_review_candidates rql "
        "WHERE rql.issue_id = rqc.issue_id)"
        f"{f' AND ({request_gate})' if request_gate else ''}"
        f"{f' AND ({candidate_gate})' if candidate_gate else ''}) "
        "ELSE EXISTS (SELECT 1 FROM issue_claim_handoffs rqh "
        "WHERE rqh.yield_event_id = rqw.id AND rqh.reason = 'needs_input') END "
        f"AND NOT {answered})"
    )
    return sql, [
        int(actor["id"]),
        *request_params,
        *candidate_params,
        *answered_params,
    ]


def last_event_sql(issue: str) -> str:
    """When something last happened on the issue behind the alias ``issue``: its
    newest event, or its creation. One seek of ``idx_activity_target``.

    Not ``issues.last_work_at``: that is work done on the issue, and leaves out
    handing it out, so an issue assigned a minute ago could still read as old. An
    imported event counts from when it arrived, never from the time it claims."""
    return (
        "COALESCE((SELECT COALESCE(rqn.imported_at, rqn.created_at) "
        "FROM activity rqn WHERE rqn.target_kind = 'issue' "
        f"AND rqn.target_id = {issue}.id ORDER BY rqn.id DESC LIMIT 1), "
        f"{issue}.created_at)"
    )


def quiet_sql(now: datetime) -> tuple[str, list]:
    """Rule 7's exclusion, true when the issue (alias ``i``) has gone quiet.

    An issue that blocks it counts as well: work that waited a month on a
    blocker would otherwise be held back the moment the blocker closed."""
    days = config.READY_QUIET_DAYS
    if days == 0:
        return "0", []
    # A century is as good as never, and stays inside what a date can hold.
    since = leases.clock_stamp(_now(now) - timedelta(days=min(days, 36_500)))
    return (
        f"({last_event_sql('i')} < ? AND NOT EXISTS (SELECT 1 FROM issue_links rql "
        "JOIN issues rqb ON rqb.id = rql.from_id WHERE rql.to_id = i.id "
        f"AND rql.kind = 'blocks' AND {last_event_sql('rqb')} >= ?))",
        [since, since],
    )


def answered_sql(
    *,
    issue_ref: str,
    after_ref: str,
    settler_ref: str,
    humans_only: bool = False,
    answerer_sql: str = "",
) -> tuple[str, list]:
    """True when a settlement has been answered: a native act in
    ``ANSWER_VERBS`` on the issue ``issue_ref``, newer than the event
    ``after_ref``, by an account other than ``settler_ref`` and not the
    Automation actor. ``answerer_sql``, a condition on the act ``rqa``, narrows
    who may answer: :func:`build_to_check` counts only those who answer for
    the issue.

    The ready rule lifts its hold with exactly this (``humans_only`` off; its SQL
    and parameters are unchanged by U7). The operator's open questions narrow it
    with ``humans_only``: there only a non-agent account's act answers, so
    another agent's "+1", or an agent's second account, cannot read a question
    to the operator as answered (U7). Ordered by activity id, never by
    timestamp. The ``*_ref`` arguments are SQL expressions from the caller's
    query."""
    humans = (
        " AND rqa.actor_id IN (SELECT rqh.id FROM users rqh WHERE rqh.is_agent = 0)"
        if humans_only
        else ""
    )
    where, params = _answer_where(
        issue_ref=issue_ref,
        after_ref=after_ref,
        settler_ref=settler_ref,
        answerer_sql=answerer_sql,
        humans=humans,
    )
    return (
        "EXISTS (SELECT 1 FROM activity rqa WHERE rqa.imported_at IS NULL "
        f"AND {where})",
        params,
    )


def first_answer_sql(
    *, issue_ref: str, after_ref: str, settler_ref: str, answerer_sql: str
) -> tuple[str, list]:
    """The id of the act that answered a settlement, by :func:`answered_sql`'s
    own rule: the oldest one, or NULL while none has (P2)."""
    where, params = _answer_where(
        issue_ref=issue_ref,
        after_ref=after_ref,
        settler_ref=settler_ref,
        answerer_sql=answerer_sql,
    )
    return (
        "(SELECT rqa.id FROM activity rqa WHERE rqa.imported_at IS NULL "
        f"AND {where} ORDER BY rqa.id LIMIT 1)",
        params,
    )


def _answer_where(
    *,
    issue_ref: str,
    after_ref: str,
    settler_ref: str,
    answerer_sql: str,
    humans: str = "",
) -> tuple[str, list]:
    """What else makes the native act ``rqa`` an answer to the settlement
    ``after_ref``: each caller states the native filter itself, which the
    imported-at guard reads in its own text."""
    return (
        f"rqa.target_kind = 'issue' AND rqa.target_id = {issue_ref} "
        f"AND rqa.id > {after_ref} "
        f"AND rqa.verb IN ({_ANSWER_LIST}) "
        f"AND rqa.actor_id != {settler_ref} "
        "AND rqa.actor_id NOT IN (SELECT rqu.id FROM users rqu "
        f"WHERE rqu.email = ? AND rqu.is_agent = 1){humans}"
        f"{f' AND ({answerer_sql})' if answerer_sql else ''}",
        [AUTOMATION_ACTOR_EMAIL],
    )


def _claimable_clauses(
    actor: dict, *, now: datetime, category_expr: str
) -> tuple[list[str], list]:
    """Rules 2 to 5, each a clause over issue alias ``i``, with their params in
    clause order."""
    categories = ", ".join(f"'{c}'" for c in _READY_CATEGORIES)
    clauses = [
        f"{category_expr} IN ({categories})",
        f"NOT {leases.live_lease_sql('i.id')}",
        f"NOT {dependencies.open_blocker_exists_sql('i.id')}",
    ]
    params: list = [leases.clock_stamp(_now(now))]
    if not identity.is_admin(actor):
        clauses.append(
            "(i.assignee_id = ? OR EXISTS (SELECT 1 FROM issue_contributors qrc "
            "WHERE qrc.issue_id = i.id AND qrc.user_id = ?))"
        )
        params.extend([int(actor["id"]), int(actor["id"])])
    return clauses, params


def ready_clause(
    conn: sqlite3.Connection,
    actor: dict | None,
    *,
    now: datetime,
    category_expr: str,
    gone_quiet: bool = False,
) -> tuple[str, list]:
    """Rules 2 to 7 as one SQL clause over issue alias ``i``; with
    ``gone_quiet``, the issues rule 7 alone keeps out (``is:quiet``).

    ``category_expr`` is the caller's status-category expression (each caller
    owns its own ``project_statuses`` join and alias). Visibility (rule 1) and the
    archived default are the caller's, as in every list. Raises
    :class:`ReadyQueueError` for no actor: "ready for me" needs a me."""
    if actor is None:
        atom = "is:quiet" if gone_quiet else "is:ready"
        raise ReadyQueueError(f"'{atom}' needs an authenticated caller")
    # First, the open candidates (H3): a key lookup the caller's statement can
    # be driven by, so the atom visits the issues that may be open rather than
    # every unarchived one. It removes only issues rule 2 removes, so the
    # clause, and its negation, mean what they meant.
    candidates, params = _open_candidates_sql(conn)
    clauses = [f"i.id IN ({candidates})"]
    claimable, claimable_params = _claimable_clauses(
        actor, now=now, category_expr=category_expr
    )
    clauses.extend(claimable)
    params.extend(claimable_params)
    # Last, so the cheap column and lease tests discard most rows before the
    # correlated trail reads run.
    awaiting, awaiting_params = awaiting_answer_sql(conn, actor)
    clauses.append(f"NOT {awaiting}")
    params.extend(awaiting_params)
    quiet, quiet_params = quiet_sql(now)
    clauses.append(quiet if gone_quiet else f"NOT {quiet}")
    params.extend(quiet_params)
    return "(" + " AND ".join(clauses) + ")", params


def _delegated_to_me_sql() -> str:
    return (
        "EXISTS (SELECT 1 FROM issue_contributors qrd "
        "WHERE qrd.issue_id = i.id AND qrd.user_id = ?)"
    )


def _visibility(conn: sqlite3.Connection, actor: dict) -> tuple[str, list[int]]:
    visible = access.visible_project_filter(conn, actor)
    if visible is None:
        return "", []
    if visible:
        placeholders = ",".join("?" for _ in visible)
        return (
            f" AND (i.project_id IS NULL OR i.project_id IN ({placeholders}))",
            sorted(visible),
        )
    return " AND i.project_id IS NULL", []


def _require_limit(limit: object) -> None:
    """Every lane's limit: an integer from 1 to ``MAX_READY_LIMIT``. A lane's
    total comes from the rows its limit returns, so a limit that returns none
    is refused rather than answered with a total of nothing."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("limit must be an integer")
    if not 1 <= limit <= MAX_READY_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_READY_LIMIT}")


def build_ready(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = READY_LIMIT,
    project_id: int | None = None,
) -> dict:
    """The actor's ready lane: up to ``limit`` items in claim order, with the total
    behind them, so a clipped list never reads as the whole queue. Read-only."""
    _require_limit(limit)
    if project_id is not None and (
        isinstance(project_id, bool)
        or not isinstance(project_id, int)
        or not 1 <= project_id <= MAX_SQLITE_INTEGER
    ):
        raise ValueError("project_id must be a positive signed 64-bit integer")
    current = _now(now)
    with db.transaction(conn):
        evaluated = _evaluate(
            conn,
            actor=actor,
            now=current,
            ready_limit=limit,
            held_limit=0,
            project_id=project_id,
        )
        return _ready_lane(conn, evaluated, actor=actor, now=current, limit=limit)


def build_lanes(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = READY_LIMIT,
    not_offered_limit: int = READY_LIMIT,
    project_id: int | None = None,
) -> tuple[dict, dict]:
    """The ready lane and the not-offered list from ONE evaluation of the rule:
    what :func:`build_ready` and :func:`build_not_offered` answer at the same
    instant, for a caller that needs both (the desk, and a pickup, which says
    how much went quiet when nothing is ready). Read-only; the caller
    owns the snapshot."""
    _require_limit(limit)
    _require_limit(not_offered_limit)
    current = _now(now)
    evaluated = _evaluate(
        conn,
        actor=actor,
        now=current,
        ready_limit=limit,
        held_limit=not_offered_limit,
        project_id=project_id,
    )
    return (
        _ready_lane(conn, evaluated, actor=actor, now=current, limit=limit),
        _not_offered_lane(conn, evaluated, actor=actor, limit=not_offered_limit),
    )


def unassigned_total(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    project_id: int | None = None,
) -> int:
    """How many open issues the actor may see that nobody was given: no assignee,
    no contributor and no live lease.

    None of them is ready for an agent (rule 5), so a queue that is empty while
    they exist is waiting for the operator to hand them out, not finished. The
    count is what tells the two apart. Hidden projects are not counted."""
    category = statuses.category_sql(
        status_column="i.status", category_column="rps.category"
    )
    categories = ", ".join(f"'{c}'" for c in _READY_CATEGORIES)
    candidates, params = _open_candidates_sql(conn)
    vis_sql, vis_params = _visibility(conn, actor)
    params = [*params, leases.clock_stamp(_now(now)), *vis_params]
    scope = ""
    if project_id is not None:
        scope = " AND i.project_id = ?"
        params.append(project_id)
    row = conn.execute(
        f"WITH candidate(id) AS ({candidates}) "
        "SELECT COUNT(*) AS n FROM candidate "
        "CROSS JOIN issues i ON i.id = candidate.id "
        "LEFT JOIN project_statuses rps "
        "ON rps.project_id = i.project_id AND rps.name = i.status "
        "WHERE i.archived_at IS NULL AND i.assignee_id IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM issue_contributors c WHERE c.issue_id = i.id) "
        f"AND {category} IN ({categories}) "
        f"AND NOT {leases.live_lease_sql('i.id')}{vis_sql}{scope}",
        params,
    ).fetchone()
    return int(row["n"])


#: Beyond this many closed status names the candidates are every issue: a
#: compound SELECT is limited to 500 terms, and three are spent per name.
_MAX_CLOSED_NAMES = 100

_DEFAULT_CLOSED = frozenset(
    name for name, category in statuses.DEFAULT_STATUSES if category == "done"
)


def _closed_by_name(conn: sqlite3.Connection) -> list[str]:
    """Every status name that is closed somewhere: a project's own status of
    the ``done`` category, and each default name of that category (closed in
    the backlog and in any project that does not list it). An issue whose
    status is none of these is never closed, whatever its project."""
    names = {
        row["name"]
        for row in conn.execute(
            "SELECT DISTINCT name FROM project_statuses WHERE category = 'done'"
        )
    }
    return sorted(names | _DEFAULT_CLOSED)


def _open_candidates_sql(conn: sqlite3.Connection) -> tuple[str, list]:
    """The ids of the issues that may be open, read so that an issue closed in
    its own project is not visited, decided per project as ``category_sql``
    decides it. Three kinds of read, each through a named index:

    - every status that is closed nowhere, as range reads of
      ``idx_issues_status`` between the closed names: all of these are open;
    - a closed name in the projects that list it as to-do or doing (a project
      that made ``done`` a to-do status), through ``idx_issues_project``: only
      those projects' issues are visited;
    - a closed name in the places that do not list it, where it falls to the
      neutral ``doing``: a project's own closed name (``shipped``) on an issue
      in the backlog or in a project without it. That case has no index of its
      own, so every issue carrying that name is visited through
      ``idx_issues_status`` and dropped unless its project does not list the
      name. A default closed name (``done``) falls to ``done`` there and needs
      no read.

    Every issue the rule can return is among them; the rule's own category
    test still decides."""
    closed = _closed_by_name(conn)
    if not closed or len(closed) > _MAX_CLOSED_NAMES:
        return "SELECT id FROM issues", []
    parts = ["SELECT id FROM issues INDEXED BY idx_issues_status WHERE status < ?"]
    params: list = [closed[0]]
    for low, high in zip(closed, closed[1:], strict=False):
        parts.append(
            "SELECT id FROM issues INDEXED BY idx_issues_status "
            "WHERE status > ? AND status < ?"
        )
        params.extend([low, high])
    parts.append("SELECT id FROM issues INDEXED BY idx_issues_status WHERE status > ?")
    params.append(closed[-1])
    placeholders = ",".join("?" for _ in closed)
    listing: dict[str, list[int]] = {}
    listed_open: dict[str, list[int]] = {}
    for row in conn.execute(
        "SELECT name, project_id, category FROM project_statuses "
        f"WHERE name IN ({placeholders}) ORDER BY name, project_id",
        closed,
    ):
        listing.setdefault(row["name"], []).append(int(row["project_id"]))
        if row["category"] != "done":
            listed_open.setdefault(row["name"], []).append(int(row["project_id"]))
    for name, projects in listed_open.items():
        parts.append(
            "SELECT id FROM issues INDEXED BY idx_issues_project "
            f"WHERE project_id IN ({','.join('?' for _ in projects)}) AND status = ?"
        )
        params.extend([*projects, name])
    for name in closed:
        if name in _DEFAULT_CLOSED:
            continue
        projects = listing.get(name, [])
        parts.append(
            "SELECT id FROM issues INDEXED BY idx_issues_status WHERE status = ? "
            "AND (project_id IS NULL "
            f"OR project_id NOT IN ({','.join('?' for _ in projects)}))"
        )
        params.extend([name, *projects])
    return " UNION ALL ".join(parts), params


def _evaluate(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime,
    ready_limit: int,
    held_limit: int,
    project_id: int | None,
) -> dict:
    """Rules 1 to 5 over the open candidates, and rules 6 and 7 as columns, in
    one statement: each issue is visited once, whichever lane it falls in.

    Returns the first ``ready_limit`` ready issues in claim order and the first
    ``held_limit`` issues rule 6 or 7 alone holds back, those that await an
    answer first and then in claim order, each with its lane's total, read from window functions over the same evaluation. Before
    H3 the desk asked the rule four times, as a count and a page per lane, and
    every one of them read every issue that was not archived, closed ones
    included."""
    category = statuses.category_sql(
        status_column="i.status", category_column="rps.category"
    )
    clauses, params = _claimable_clauses(actor, now=now, category_expr=category)
    awaiting, awaiting_params = awaiting_answer_sql(conn, actor)
    quiet, quiet_params = quiet_sql(now)
    vis_sql, vis_params = _visibility(conn, actor)
    candidates, candidate_params = _open_candidates_sql(conn)
    where = " AND ".join(["i.archived_at IS NULL", *clauses]) + vis_sql
    where_params = [*params, *vis_params]
    if project_id is not None:
        where += " AND i.project_id = ?"
        where_params.append(project_id)
    rows = conn.execute(
        f"WITH candidate(id) AS ({candidates}), "
        "evaluated AS MATERIALIZED (SELECT i.id, i.title, i.status, i.priority, i.created_at, "
        "i.project_id, i.project_seq, i.assignee_id, p.key AS project_key, "
        f"{_delegated_to_me_sql()} AS delegated_to_me, "
        f"{issues.PRIORITY_RANK_SQL} AS priority_rank, {awaiting} AS awaiting, "
        f"{quiet} AS quiet "
        # CROSS JOIN keeps the candidates as the outer loop: each issue row is
        # reached by its key from an open candidate, never by a walk of the
        # issues table or of every unarchived issue.
        "FROM candidate CROSS JOIN issues i ON i.id = candidate.id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "LEFT JOIN project_statuses rps "
        "ON rps.project_id = i.project_id AND rps.name = i.status "
        f"WHERE {where}), "
        "laned AS (SELECT evaluated.*, (awaiting OR quiet) AS held FROM evaluated), "
        "ranked AS (SELECT laned.*, "
        "COUNT(*) OVER (PARTITION BY held) AS lane_total, "
        "SUM(quiet AND NOT awaiting) OVER (PARTITION BY held) AS quiet_total, "
        "ROW_NUMBER() OVER (PARTITION BY held ORDER BY delegated_to_me DESC, "
        "priority_rank DESC, created_at ASC, id ASC) AS claim_rank, "
        "ROW_NUMBER() OVER (PARTITION BY held "
        "ORDER BY awaiting DESC, CASE WHEN awaiting THEN id END, "
        "delegated_to_me DESC, priority_rank DESC, created_at ASC, id ASC) "
        "AS held_rank "
        "FROM laned) "
        "SELECT * FROM ranked "
        "WHERE CASE WHEN held THEN held_rank <= ? ELSE claim_rank <= ? END",
        [
            *candidate_params,
            int(actor["id"]),
            *awaiting_params,
            *quiet_params,
            *where_params,
            held_limit,
            ready_limit,
        ],
    ).fetchall()
    ready = sorted((row for row in rows if not row["held"]), key=_claim_rank)
    held = sorted((row for row in rows if row["held"]), key=_held_rank)
    return {
        "ready": ready,
        "ready_total": int(ready[0]["lane_total"]) if ready else 0,
        "held": held,
        "held_total": int(held[0]["lane_total"]) if held else 0,
        "quiet_total": int(held[0]["quiet_total"]) if held else 0,
    }


def _claim_rank(row: sqlite3.Row) -> int:
    return int(row["claim_rank"])


def _held_rank(row: sqlite3.Row) -> int:
    return int(row["held_rank"])


def _ready_lane(
    conn: sqlite3.Connection,
    evaluated: dict,
    *,
    actor: dict,
    now: datetime,
    limit: int,
) -> dict:
    current = now
    me = int(actor["id"])
    rows = evaluated["ready"]
    total = evaluated["ready_total"]
    ids = [int(row["id"]) for row in rows]
    lapsed = _lapsed_leases(conn, ids)
    handoffs = claim_handoffs.open_handoffs_for_issues(conn, ids)
    back = _back_to_completer(conn, ids, actor=actor)
    openings = _openings(conn, ids, actor=actor)
    etags = issue_etags.current_etags(conn, ids)
    items = []
    for row in rows:
        issue_id = int(row["id"])
        handoff = handoffs.get(issue_id)
        key = None
        if row["project_key"] is not None and row["project_seq"] is not None:
            key = f"{row['project_key']}-{row['project_seq']}"
        items.append(
            {
                "issue": {
                    "id": issue_id,
                    "key": key,
                    "title": row["title"],
                    "status": row["status"],
                    "priority": row["priority"],
                    "created_at": row["created_at"],
                },
                # What the issue asks, before it is claimed (M1, D89): null
                # when the body is empty.
                "opening": openings.get(issue_id),
                # The If-Match a direct claim_issue takes, as get_issue's
                # `_etag`: a seat asks about a queued issue with claim_issue
                # and yield_claim, no read in between.
                "issue_etag": etags.get(issue_id),
                "why": {
                    "delegated_to_you": bool(row["delegated_to_me"]),
                    "assigned_to_you": row["assignee_id"] == me,
                },
                # A lapsed possession: ready again, and who held it last. Shown,
                # never cleared — the next claim is the deliberate re-acquisition.
                "previous_lease": lapsed.get(issue_id),
                "open_handoff": None
                if handoff is None
                else _offered_handoff(handoff, issue_id, me),
                # You completed this and another account answered (E5.3): who,
                # when and how, so "ready" reads as "came back", not as new.
                "back_to_you": back.get(issue_id),
            }
        )
    return {
        "schema": SCHEMA,
        "observed_at": leases.clock_stamp(current),
        "items": items,
        "total": total,
        "limit": limit,
        "clipped": total > len(items),
        "held_by_you": leases.count_active_leases_held_by(
            conn, holder_id=me, now=current
        ),
        "meaning": READY_MEANING,
    }


def openings(
    conn: sqlite3.Connection, issue_ids: list[int], *, actor: dict | None
) -> dict[int, dict]:
    """:func:`_openings` for a caller outside the ready lane: the issues the
    caller names must already be ones the actor may see (P5)."""
    return _openings(conn, issue_ids, actor=actor)


def _openings(
    conn: sqlite3.Connection, issue_ids: list[int], *, actor: dict | None
) -> dict[int, dict]:
    """Each issue's :func:`opening`, by id; an issue whose body is empty (or
    blank) has none. One read of at most ``OPENING_MAX`` + 1 characters per
    issue past its leading blank space, by key, and one for the authors. The
    lane's openings share :data:`OPENINGS_BUDGET` (:func:`opening_share`).

    The issues are the lane's own rows, which the ready rule already limited
    to what the actor may see, so this shows no body the actor could not read
    with get_issue. The author is the account that wrote the issue's current
    text, as the actor may see it (``authorship.issue_text_authors``)."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    rows = conn.execute(
        "SELECT id, total, lead, substr(body, lead + 1, ?) AS head FROM ("
        "SELECT id, body, length(body) AS total, "
        "length(body) - length(ltrim(body, char(32, 9, 10, 13))) AS lead "
        f"FROM issues WHERE id IN ({placeholders}))",
        [OPENING_MAX + 1, *issue_ids],
    ).fetchall()
    found = {
        int(row["id"]): row
        for row in rows
        if row["head"] and row["total"] > row["lead"]
    }
    authors = authorship.issue_text_authors(conn, list(found), actor=actor)
    limit = opening_share(
        [int(row["total"]) - int(row["lead"]) for row in found.values()]
    )
    return {
        issue_id: opening(
            row["head"],
            issue_id=issue_id,
            start=int(row["lead"]),
            rest=int(row["total"]) - int(row["lead"]),
            author=authors.get(issue_id),
            limit=limit,
        )
        for issue_id, row in found.items()
    }


def opening_share(lengths: list[int]) -> int:
    """How many characters each opening of one lane may take (D96), given the
    length of each body: the most that keeps them within
    :data:`OPENINGS_BUDGET` together when every body no longer than it is
    whole, between ``OPENING_CHARS`` and ``OPENING_MAX``. Short bodies leave
    their unused share to the longer ones. A lane with more bodies than the
    budget holds at ``OPENING_CHARS`` each gives each that much, as a lane did
    before the openings shared anything."""
    remaining, left = OPENINGS_BUDGET, len(lengths)
    for length in sorted(min(length, OPENING_MAX) for length in lengths):
        share = remaining // left
        if length > share:
            return max(OPENING_CHARS, share)
        remaining -= length
        left -= 1
    return OPENING_MAX


def opening(
    head: str,
    *,
    issue_id: int,
    start: int,
    rest: int,
    author: dict | None,
    limit: int = OPENING_CHARS,
) -> dict:
    """The opening of an issue's body (M1): ``text``, ``clipped``, the call
    that reads the rest (``next``, null when nothing is cut) and the text's
    ``authored_by``.

    ``head`` is the body from ``start`` (past its leading blank space) on, at
    least ``limit`` + 1 characters of it when there are that many; ``rest`` is
    how many characters the body has from ``start``. A body that fits is
    whole. A longer one is cut after its last line within ``limit``
    characters, so no line is shown in part; when that line ends in the
    window's first half (a heading over one long paragraph), it is cut at the
    last space instead, and failing that at the limit itself. ``next`` is
    ``get_issue`` with ``body_offset`` at the first character not shown, so it
    reads exactly the rest. ``limit`` is the lane's share
    (:func:`opening_share`)."""
    if rest <= limit:
        return {
            "text": head.rstrip(),
            "clipped": False,
            "next": None,
            authorship.KEY: author,
        }
    window = head[: limit + 1]
    half = limit // 2
    cut = window.rfind("\n")
    if cut < half:
        cut = window.rfind(" ")
    if cut < half:
        shown, resume = limit, limit
    else:
        shown, resume = cut, cut + 1
    return {
        "text": head[:shown].rstrip(),
        "clipped": True,
        "next": {
            "tool": "get_issue",
            "arguments": {"issue_id": issue_id, "body_offset": start + resume},
        },
        authorship.KEY: author,
    }


def _offered_handoff(handoff: dict, issue_id: int, reader: int) -> dict:
    """An open handoff as the ready lane and the pickup offer it (Q5.1): who
    yielded and why, the blocking question, and what other accounts have said
    on the issue since, so whoever claims reads the answer with the question
    and not only a token to go and resume. The question and each reply are
    another account's words: ``authored_by`` names whose.

    The reader's own handoff is resumed by the claim that takes it once it
    is answered (D91), so its ``next`` is that claim."""
    author = handoff[authorship.KEY]
    offered = {
        "handoff_token": handoff["handoff_token"],
        "reason": handoff["reason"],
        "yielded_by": handoff["yielded"]["actor_name"],
        "yielded_at": handoff["yielded"]["created_at"],
        "blocking_question": handoff["blocking_question"],
        authorship.KEY: author,
        "next": next_call.call(
            "claim_next_ready",
            "yours: the claim that takes this issue resumes it once it is "
            "answered; unanswered, it stays open for the operator",
        )
        if author is not None and author["id"] == reader
        else next_call.call(
            "resume_claim_handoff",
            "after claiming, with the generation the claim answers",
            issue_id=issue_id,
            handoff_token=handoff["handoff_token"],
        ),
    }
    if "replies" in handoff:
        offered["replies"] = handoff["replies"]
        offered["replies_total"] = handoff["replies_total"]
    return offered


def build_not_offered(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = READY_LIMIT,
) -> dict:
    """The issues rule 6 or 7 alone keeps out of this actor's ready lane: every
    other ready rule holds, visibility included, but the work awaits an answer
    or has gone quiet. Each row says why. Read-only; the caller owns the snapshot (the desk's).

    ``limit`` is validated as the ready lane's is (from 1 to
    ``MAX_READY_LIMIT``): before H3 a limit of 0 or below was passed to SQL as
    is, and no product caller passes one."""
    _require_limit(limit)
    evaluated = _evaluate(
        conn,
        actor=actor,
        now=_now(now),
        ready_limit=0,
        held_limit=limit,
        project_id=None,
    )
    return _not_offered_lane(conn, evaluated, actor=actor, limit=limit)


def _not_offered_lane(
    conn: sqlite3.Connection, evaluated: dict, *, actor: dict, limit: int
) -> dict:
    rows = evaluated["held"]
    total = evaluated["held_total"]
    settlements = _latest_settlements(
        conn, [int(row["id"]) for row in rows if row["awaiting"]]
    )
    me = int(actor["id"])
    items = []
    for row in rows:
        key = None
        if row["project_key"] is not None and row["project_seq"] is not None:
            key = f"{row['project_key']}-{row['project_seq']}"
        item: dict = {
            "kind": "not_offered",
            "issue": {
                "id": int(row["id"]),
                "key": key,
                "title": row["title"],
                "status": row["status"],
                "priority": row["priority"],
            },
        }
        items.append(item)
        if not row["awaiting"]:
            item["reason"] = GONE_QUIET
            continue
        settled = settlements[int(row["id"])]
        mine = settled["actor_id"] == me
        item.update(
            {
                "reason": (
                    COMPLETED_BY_YOU
                    if settled["verb"] == "claim_completed"
                    else AWAITING_ANSWER
                ),
                "settled_by_you": mine,
                # Your own act's time only: another account's is not yours to read
                # here.
                "settled_at": settled["created_at"] if mine else None,
            }
        )
    lane = {
        "items": items,
        "total": total,
        "limit": limit,
        "clipped": total > len(items),
        "meaning": NOT_OFFERED_MEANING,
    }
    if evaluated["quiet_total"]:
        lane["quiet_total"] = evaluated["quiet_total"]
    return lane


def _latest_settlements(
    conn: sqlite3.Connection, issue_ids: list[int]
) -> dict[int, dict]:
    """The newest native settlement on each issue: verb, settler and time. The
    same choice rule 6 makes, read back for the rows it excluded."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    rows = conn.execute(
        "SELECT a.target_id, a.verb, a.actor_id, a.created_at FROM activity a "
        "WHERE a.id IN (SELECT MAX(s.id) FROM activity s "
        "WHERE s.target_kind = 'issue' "
        f"AND s.target_id IN ({placeholders}) "
        f"AND s.verb IN ({_SETTLEMENT_LIST}) AND s.imported_at IS NULL "
        "GROUP BY s.target_id) AND a.imported_at IS NULL",
        issue_ids,
    ).fetchall()
    return {
        int(row["target_id"]): {
            "verb": row["verb"],
            "actor_id": int(row["actor_id"]),
            "created_at": row["created_at"],
        }
        for row in rows
    }


def _back_to_completer(
    conn: sqlite3.Connection, issue_ids: list[int], *, actor: dict
) -> dict[int, dict]:
    """For each issue whose newest native settlement is ``actor``'s own
    completion: the first answer after it (rule 6's own definition), as who,
    when and how. That answer is what made the issue ready for its completer
    again; an issue with no entry is ready for another reason (never completed
    by this actor, or a review request named it). An answer the actor may not
    read as an event gives no entry."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    gate, gate_params = access.event_visibility_clause(conn, actor, alias="ba")
    rows = conn.execute(
        "SELECT bs.target_id, ba.verb, ba.created_at, ba.actor_id, bu.name "
        "FROM activity bs JOIN activity ba ON ba.id = ("
        "SELECT MIN(bx.id) FROM activity bx WHERE bx.target_kind = 'issue' "
        "AND bx.target_id = bs.target_id AND bx.id > bs.id "
        f"AND bx.imported_at IS NULL AND bx.verb IN ({_ANSWER_LIST}) "
        "AND bx.actor_id != bs.actor_id AND bx.actor_id NOT IN ("
        "SELECT bz.id FROM users bz WHERE bz.email = ? AND bz.is_agent = 1)) "
        "JOIN users bu ON bu.id = ba.actor_id "
        "WHERE bs.id IN (SELECT MAX(bm.id) FROM activity bm "
        f"WHERE bm.target_kind = 'issue' AND bm.target_id IN ({placeholders}) "
        f"AND bm.verb IN ({_SETTLEMENT_LIST}) AND bm.imported_at IS NULL "
        "GROUP BY bm.target_id) AND bs.imported_at IS NULL "
        "AND bs.verb = 'claim_completed' AND bs.actor_id = ?"
        f"{f' AND ({gate})' if gate else ''}",
        [AUTOMATION_ACTOR_EMAIL, *issue_ids, int(actor["id"]), *gate_params],
    ).fetchall()
    return {
        int(row["target_id"]): {
            "by": {"id": int(row["actor_id"]), "name": row["name"]},
            "at": row["created_at"],
            "how": row["verb"],
        }
        for row in rows
    }


def _key(row: sqlite3.Row) -> str | None:
    if row["project_key"] is None or row["project_seq"] is None:
        return None
    return f"{row['project_key']}-{row['project_seq']}"


def build_blocked(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = BLOCKED_LIMIT,
) -> dict:
    """The actor's own issues that rule 4 alone keeps out of its ready lane
    (habit E4.3): assigned or delegated to it, visible, to-do or doing, no live
    lease, and a blocker that is not done. In claim order, with the open
    blockers the actor may see and a count of those it may not.

    Before this an assigned issue that waited on another was on no lane at
    all: its seat read "nothing is asked of you and nothing is ready", polled
    the whole feed and read verbs to learn when to start. An admin's lane is
    its own issues too, never every blocked issue it could claim. Read-only;
    the caller owns the snapshot."""
    _require_limit(limit)
    me = int(actor["id"])
    category = statuses.category_sql(
        status_column="i.status", category_column="rps.category"
    )
    categories = ", ".join(f"'{c}'" for c in _READY_CATEGORIES)
    vis_sql, vis_params = _visibility(conn, actor)
    candidates, candidate_params = _open_candidates_sql(conn)
    rows = conn.execute(
        f"WITH candidate(id) AS ({candidates}) "
        "SELECT i.id, i.title, i.project_seq, p.key AS project_key, "
        "COUNT(*) OVER () AS lane_total "
        "FROM candidate CROSS JOIN issues i ON i.id = candidate.id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "LEFT JOIN project_statuses rps "
        "ON rps.project_id = i.project_id AND rps.name = i.status "
        f"WHERE i.archived_at IS NULL AND {category} IN ({categories}) "
        f"AND NOT {leases.live_lease_sql('i.id')} "
        f"AND {dependencies.open_blocker_exists_sql('i.id')} "
        "AND (i.assignee_id = ? OR EXISTS (SELECT 1 FROM issue_contributors qrc "
        f"WHERE qrc.issue_id = i.id AND qrc.user_id = ?)){vis_sql} "
        f"ORDER BY {issues.PRIORITY_RANK_SQL} DESC, i.created_at ASC, i.id ASC "
        "LIMIT ?",
        [
            *candidate_params,
            leases.clock_stamp(_now(now)),
            me,
            me,
            *vis_params,
            limit,
        ],
    ).fetchall()
    ids = [int(row["id"]) for row in rows]
    seen = dependencies.open_blockers_by_issue(conn, ids, actor=actor)
    every = dependencies.open_blockers_by_issue(conn, ids)
    items = [
        {
            "issue": {"id": int(row["id"]), "key": _key(row), "title": row["title"]},
            "blocked_by": seen[int(row["id"])],
            "hidden_blockers": len(every[int(row["id"])]) - len(seen[int(row["id"])]),
        }
        for row in rows
    ]
    total = int(rows[0]["lane_total"]) if rows else 0
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "clipped": total > len(items),
        "meaning": BLOCKED_MEANING,
    }


def build_to_check(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = TO_CHECK_LIMIT,
) -> dict:
    """Work another account completed and left open, on the desk of whoever
    answers for it (habit E5.1): rule 6 read from the other side.

    An open issue the actor answers for (``accountable.checkers``: it created
    or is assigned the issue or its parent, or delegated the issue to whoever
    completed it), whose newest native settlement is another account's
    ``claim_completed`` that nobody who answers for it has answered
    (:func:`answered_sql`, the ready rule's own definition, narrowed to those
    accounts), and that nobody holds. So the row leaves this lane when one of
    them comments, changes its status or assignment or claims it, and when the
    issue closes, unless its completer closed it (D85): an issue closed by the
    completion itself stays, marked ``closed``, for
    :data:`TO_CHECK_CLOSED_WINDOW`, since closing your own work is not a
    check of it. Oldest completion first.

    In the habit study three slices were finished and left open for the
    conductor, whose desk said nothing was asked of it. In its acceptance run
    a peer's passing check, a comment, answered two completions, and the
    slices left the conductor's desk as though checked (E9). A comment by
    anyone else offers the issue back to its completer (rule 6) and leaves it
    here. Visibility is the actor's, for the issue and for the completion
    event. Read-only; the caller owns the snapshot."""
    _require_limit(limit)
    me = int(actor["id"])
    current = _now(now)
    closed_since = leases.clock_stamp(current - TO_CHECK_CLOSED_WINDOW)
    vis_sql, vis_params = _visibility(conn, actor)
    gate, gate_params = access.event_visibility_clause(conn, actor, alias="tc")
    answered, answered_params = answered_sql(
        issue_ref="i.id",
        after_ref="tc.id",
        settler_ref="tc.actor_id",
        answerer_sql=ANSWERS_FOR_SQL,
    )
    rows = conn.execute(
        # The issues a row can come from, and no others (M8 of
        # docs/plans/archive/MEASURED_SPEC.md): the open ones that are not archived,
        # off the open/closed idle index, and the issues of every native
        # completion since the closed window began, off the verb and time
        # index. A closed issue is listed only when its newest settlement is a
        # completion inside the window, which is in the second set. This read
        # walked every issue that was not archived, open or closed, with the
        # correlated reads below on each. Each set names its index: with
        # statistics the planner may otherwise walk the issues table or the
        # trail (docs/PERFORMANCE.md, the plan tests).
        "WITH candidate(id) AS ("
        "SELECT oi.id FROM issues oi INDEXED BY idx_issues_closed_idle "
        "WHERE oi.archived_at IS NULL AND oi.status_closed = 0 "
        "UNION SELECT wc.target_id FROM activity wc "
        "INDEXED BY idx_activity_verb_window "
        "WHERE wc.verb = 'claim_completed' AND wc.created_at >= ? "
        "AND wc.imported_at IS NULL AND wc.target_kind = 'issue') "
        "SELECT i.id, i.title, i.project_seq, p.key AS project_key, "
        "tc.actor_id AS completer_id, tu.name AS completer_name, "
        "tc.created_at AS completed_at, tc.detail AS completion_detail, "
        "i.status_closed, "
        "COUNT(*) OVER () AS lane_total "
        "FROM candidate CROSS JOIN issues i ON i.id = candidate.id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "LEFT JOIN issues tp ON tp.id = i.parent_id "
        "JOIN activity tc ON tc.id = (SELECT ts.id FROM activity ts "
        "WHERE ts.target_kind = 'issue' AND ts.target_id = i.id "
        f"AND ts.verb IN ({_SETTLEMENT_LIST}) AND ts.imported_at IS NULL "
        "ORDER BY ts.id DESC LIMIT 1) "
        "JOIN users tu ON tu.id = tc.actor_id "
        "WHERE i.archived_at IS NULL "
        # Open, or closed by its completer (nobody who answers for it has
        # acted since, below) within the window (D85).
        "AND (i.status_closed = 0 OR tc.created_at >= ?) "
        "AND tc.verb = 'claim_completed' AND tc.actor_id != ? "
        "AND (i.created_by = ? OR i.assignee_id = ? "
        "OR tp.created_by = ? OR tp.assignee_id = ? "
        "OR EXISTS (SELECT 1 FROM issue_contributors td "
        "WHERE td.issue_id = i.id AND td.user_id = tc.actor_id "
        "AND td.added_by = ?)) "
        f"AND NOT {answered} AND NOT {leases.live_lease_sql('i.id')}"
        f"{vis_sql}{f' AND ({gate})' if gate else ''} "
        "ORDER BY tc.id ASC LIMIT ?",
        [
            closed_since,
            closed_since,
            *[me] * 6,
            *answered_params,
            leases.clock_stamp(current),
            *vis_params,
            *gate_params,
            limit,
        ],
    ).fetchall()
    items = []
    for row in rows:
        item = {
            "issue": {"id": int(row["id"]), "key": _key(row), "title": row["title"]},
            "completed_by": {
                "id": int(row["completer_id"]),
                "name": row["completer_name"],
            },
            "completed_at": row["completed_at"],
        }
        if row["status_closed"]:
            item["closed"] = True
        # The report the completion carried, as its completer wrote it (M6):
        # the completion is the row's own event, which the gate above let
        # this reader see. What the run spent is not part of a check.
        report = lease_commands.reported_completion(
            {
                "verb": "claim_completed",
                "detail": row["completion_detail"],
                "imported_at": None,
            }
        )
        if report is not None:
            report.pop("usage", None)
            if report:
                item["report"] = report
        items.append(item)
    _with_asked_and_said(conn, items, reader_id=me)
    # What the forge's CI said of each commit it reported (operator
    # specification O6, M6): absent when no source reported any. ``ci`` is
    # the newest commit in brief, as the work context's own block names it.
    commits = forge.commits_ci(conn, [item["issue"]["id"] for item in items])
    for item in items:
        found = commits.get(item["issue"]["id"])
        if found is not None:
            newest = found["items"][0]
            item["ci"] = {key: newest[key] for key in ("state", "commit", "said_by")}
            item["ci_commits"] = found
    total = int(rows[0]["lane_total"]) if rows else 0
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "clipped": total > len(items),
        "meaning": TO_CHECK_MEANING,
    }


def build_checked(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = CHECKED_LIMIT,
) -> dict:
    """The other side of :func:`build_to_check` (P2): completions from the
    last :data:`TO_CHECK_CLOSED_WINDOW` on issues the actor answers for that
    one of the accounts who answer for them has answered, by
    :func:`answered_sql`'s rule narrowed as the to-check lane narrows it.
    Each row names the answer, the oldest act after the newest completion:
    who, when, which verb and, for a comment, its opening words. Newest
    answer first.

    In the measured runs the operator's last check-in found an empty desk and
    read the thread of every issue in the project, 10 to 14 calls, to learn
    what the lane had already decided: that each completion had been checked
    by it, and which had been sent back. Visibility is the actor's, for the
    issue and for both events. Read-only; the caller owns the snapshot."""
    _require_limit(limit)
    me = int(actor["id"])
    current = _now(now)
    since = leases.clock_stamp(current - TO_CHECK_CLOSED_WINDOW)
    vis_sql, vis_params = _visibility(conn, actor)
    completed_gate, completed_params = access.event_visibility_clause(
        conn, actor, alias="tc"
    )
    answer_gate, answer_params = access.event_visibility_clause(conn, actor, alias="ra")
    first, first_params = first_answer_sql(
        issue_ref="i.id",
        after_ref="tc.id",
        settler_ref="tc.actor_id",
        answerer_sql=ANSWERS_FOR_SQL,
    )
    gates = "".join(f" AND ({gate})" for gate in (completed_gate, answer_gate) if gate)
    rows = conn.execute(
        # The issues of every native completion in the window, off the verb
        # and time index, as the to-check lane's own candidate set.
        "WITH candidate(id) AS ("
        "SELECT wc.target_id FROM activity wc "
        "INDEXED BY idx_activity_verb_window "
        "WHERE wc.verb = 'claim_completed' AND wc.created_at >= ? "
        "AND wc.imported_at IS NULL AND wc.target_kind = 'issue') "
        "SELECT i.id, i.title, i.project_seq, p.key AS project_key, "
        "tc.actor_id AS completer_id, tu.name AS completer_name, "
        "tc.created_at AS completed_at, i.status_closed, "
        "ra.id AS answer_id, ra.actor_id AS answerer_id, ru.name AS answerer_name, "
        "ra.verb AS answer_verb, ra.created_at AS answered_at, "
        "ra.detail AS answer_detail, "
        "COUNT(*) OVER () AS lane_total "
        "FROM (SELECT DISTINCT id FROM candidate) c "
        "CROSS JOIN issues i ON i.id = c.id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "LEFT JOIN issues tp ON tp.id = i.parent_id "
        "JOIN activity tc ON tc.id = (SELECT ts.id FROM activity ts "
        "WHERE ts.target_kind = 'issue' AND ts.target_id = i.id "
        f"AND ts.verb IN ({_SETTLEMENT_LIST}) AND ts.imported_at IS NULL "
        "ORDER BY ts.id DESC LIMIT 1) "
        "JOIN users tu ON tu.id = tc.actor_id "
        f"JOIN activity ra ON ra.id = {first} "
        "JOIN users ru ON ru.id = ra.actor_id "
        "WHERE i.archived_at IS NULL "
        "AND tc.verb = 'claim_completed' AND tc.actor_id != ? "
        "AND tc.created_at >= ? "
        "AND (i.created_by = ? OR i.assignee_id = ? "
        "OR tp.created_by = ? OR tp.assignee_id = ? "
        "OR EXISTS (SELECT 1 FROM issue_contributors td "
        "WHERE td.issue_id = i.id AND td.user_id = tc.actor_id "
        "AND td.added_by = ?))"
        f"{vis_sql}{gates} "
        "ORDER BY ra.id DESC LIMIT ?",
        [
            since,
            *first_params,
            me,
            since,
            *[me] * 5,
            *vis_params,
            *completed_params,
            *answer_params,
            limit,
        ],
    ).fetchall()
    items = []
    for row in rows:
        item: dict = {
            "issue": {"id": int(row["id"]), "key": _key(row), "title": row["title"]},
            "completed_by": {
                "id": int(row["completer_id"]),
                "name": row["completer_name"],
            },
            "completed_at": row["completed_at"],
        }
        if row["status_closed"]:
            item["closed"] = True
        answer: dict = {
            "by": {"id": int(row["answerer_id"]), "name": row["answerer_name"]},
            "at": row["answered_at"],
            "how": row["answer_verb"],
        }
        said = (
            comments.said_at(
                conn,
                int(row["id"]),
                int(row["answerer_id"]),
                at=row["answered_at"],
                event_id=int(row["answer_id"]),
                chars=CHECKED_SAID_CHARS,
            )
            if row["answer_verb"] == "commented"
            else None
        )
        if said is not None:
            text = said["excerpt"].strip()
            if said["body_chars"] > CHECKED_SAID_CHARS:
                text = said["excerpt"].rstrip() + _CUT
            answer["comment_id"] = said["id"]
            answer["text"] = text
        elif row["answer_detail"] and row["answer_verb"] != "commented":
            answer["text"] = _cut_text(
                str(row["answer_detail"]), CHECKED_SAID_CHARS, at_line=False
            )
        item["answer"] = answer
        items.append(item)
    total = int(rows[0]["lane_total"]) if rows else 0
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "clipped": total > len(items),
        "meaning": CHECKED_MEANING,
    }


def _with_asked_and_said(
    conn: sqlite3.Connection, items: list[dict], *, reader_id: int
) -> None:
    """What each row's issue asked and what its completer said of it (M6).

    ``issue.body`` is the issue's body, on the issue ref whose text it is:
    a check compares the work with what was asked, and the success criteria
    alone often say only "the rules above hold". ``note`` is the newest
    comment the completer wrote on the issue, when there is one, and
    ``more_comments`` how many other comments on it the reader did not
    write, so a checker can tell a thread with nothing more in it from one
    worth reading. In the measured runs the operator read each finished
    issue with ``get_issue`` and ``list_issue_comments`` (24 to 46 calls a
    run, about half of what it asked Athena) because the row carried neither.
    A first build counted every comment: the operator opened each thread
    whose one comment was its own answer, and none whose count was 0.

    ``yours`` is what the reader itself wrote on the issue, newest first
    (P1): an answer, an approval, a change of scope, which the work is
    checked against as much as the body is. Leaving them uncounted did not
    stop the reads: an operator that starts each check-in with no memory
    opened the thread of every issue on which it had answered a question or
    changed the scope, to compare the work with what it said (17 of 57
    thread reads in three runs). ``more_comments`` counts what the row does
    not show, the reader's older comments included. The rows shown, each by
    key."""
    if not items:
        return
    ids = [item["issue"]["id"] for item in items]
    placeholders = ",".join("?" for _ in ids)
    bodies = {
        int(row["id"]): row["body"]
        for row in conn.execute(
            f"SELECT id, body FROM issues WHERE id IN ({placeholders})", ids
        )
    }
    counts = comments.count_by_others(conn, ids, reader_id=reader_id)
    for item in items:
        issue_id = item["issue"]["id"]
        body = (bodies.get(issue_id) or "").strip()
        if body:
            item["issue"]["body"] = body
        said = comments.newest_by(conn, issue_id, item["completed_by"]["id"])
        if said is not None and not said["body"].strip():
            said = None
        mine, written = comments.newest_page_by(
            conn, issue_id, reader_id, limit=TO_CHECK_YOURS_LIMIT
        )
        # The note is one of the comments the reader did not write; the
        # reader's comments past the newest few are not shown either.
        item["more_comments"] = max(
            counts.get(issue_id, 0) - int(said is not None), 0
        ) + max(written - len(mine), 0)
        if said is not None:
            item["note"] = {
                "comment_id": int(said["id"]),
                "text": said["body"].strip(),
                "at": said["created_at"],
            }
        yours = [
            {
                "comment_id": int(comment["id"]),
                "text": comment["body"].strip(),
                "at": comment["created_at"],
            }
            for comment in mine
            if comment["body"].strip()
        ]
        if yours:
            item["yours"] = yours


#: The keys of a to-check row that its check reads, beside its issue's
#: ``body``; together they are what its share bounds.
_CHECK_DETAIL = ("report", "note", "yours", "ci_commits")
#: How a row over its share is cut: every text to the first of these lengths
#: that fits, its lists whole; then every list to the first of these lengths
#: that fits, its texts at the shortest.
_TEXT_CAPS = (600, 300, 160, 80)
_LIST_KEEPS = (10, 5, 3, 2, 1, 0)
_CUT = "\u2026"


def check_detail_text(row: dict) -> str:
    """A to-check row's body (or the success criteria a cut left of it),
    report, note, the reader's own comments and commits, as the compact JSON
    :data:`TO_CHECK_DETAIL_CHARS` measures."""
    detail = {key: row[key] for key in _CHECK_DETAIL if key in row}
    for part in ("body", "success_criteria"):
        if part in row["issue"]:
            detail[part] = row["issue"][part]
    return json.dumps(detail, ensure_ascii=False, separators=(",", ":"))


def _cut_text(text: str, cap: int, *, at_line: bool) -> str:
    if len(text) <= cap:
        return text
    kept = text[:cap]
    if at_line and "\n" in kept[cap // 2 :]:
        kept = kept[: kept.rindex("\n")]
    return kept.rstrip() + _CUT


def _capped(value: object, cap: int) -> object:
    """``value`` with every text longer than ``cap`` cut; an account's
    ``authored_by`` is left as it is."""
    if isinstance(value, str):
        return _cut_text(value, cap, at_line=False)
    if isinstance(value, list):
        return [_capped(item, cap) for item in value]
    if isinstance(value, dict):
        return {
            key: inner if key == authorship.KEY else _capped(inner, cap)
            for key, inner in value.items()
        }
    return value


def _cut_row(whole: dict, row: dict, cap: int, keep: int | None) -> None:
    """Write ``whole``'s detail into ``row``: texts cut to ``cap``, and lists
    to their first ``keep`` items (None: whole). A commit list keeps its
    newest commit, which the row's ``ci`` names."""
    for key in _CHECK_DETAIL:
        if key in whole:
            row[key] = copy.deepcopy(whole[key])
    body = whole["issue"].get("body")
    if body is not None:
        # A body that must be cut gives way to its success criteria, the part
        # a check reads first, by the work order's own rule; a body with no
        # such part is cut at a line.
        criteria = work_order.sections(body).get("success_criteria")
        row["issue"].pop("body", None)
        row["issue"].pop("success_criteria", None)
        if criteria:
            row["issue"]["success_criteria"] = _cut_text(criteria, cap, at_line=True)
        else:
            row["issue"]["body"] = _cut_text(body, cap, at_line=True)
    if "report" in row:
        row["report"] = _capped(row["report"], cap)
    if "note" in row:
        row["note"]["text"] = _cut_text(row["note"]["text"], cap, at_line=False)
    for comment in row.get("yours", []):
        comment["text"] = _cut_text(comment["text"], cap, at_line=False)
    if keep is None:
        return
    if "yours" in row:
        # Newest first, so the comments kept are the latest said.
        row["yours"] = row["yours"][: max(keep, 1)]
    report = row.get("report", {})
    for name in ("results", "evidence", "unfinished", "uncertainty"):
        if name in report:
            report[name] = report[name][:keep]
    commits = row.get("ci_commits")
    if commits is not None and len(commits["items"]) > max(keep, 1):
        commits["items"] = commits["items"][: max(keep, 1)]
        commits["clipped"] = True


def _shares(sizes: list[int], total: int) -> list[int]:
    """Each row's share of ``total``: what it needs when that is no more
    than an equal share of what is left, the smallest first, and an equal
    share of the rest for every row that needs more (P1). Rows that all need
    more than an equal share get exactly that."""
    shares = [0] * len(sizes)
    left, rows = total, len(sizes)
    for index in sorted(range(len(sizes)), key=lambda at: sizes[at]):
        equal = left // rows
        shares[index] = min(sizes[index], equal)
        left -= shares[index]
        rows -= 1
    return shares


def fit_to_check(lane: dict) -> None:
    """Hold each row's body, report, note, own comments and commits to its
    share of :data:`TO_CHECK_DETAIL_CHARS` (M6), in place: a row that needs
    less than an equal share leaves the rest to the rows that need more
    (P1). A row over its share is cut, least first: its texts, then its
    lists, keeping what was written first (of the reader's own comments and
    the commits, the newest). It then says ``clipped`` and names, as
    ``next``, the work context that reads the issue whole. The desk calls
    this once its rows carry their authors, so a share counts what the desk
    sends."""
    items = lane["items"]
    if not items:
        return
    shares = _shares(
        [len(check_detail_text(row)) for row in items], TO_CHECK_DETAIL_CHARS
    )
    trials = [(cap, None) for cap in _TEXT_CAPS] + [
        (_TEXT_CAPS[-1], keep) for keep in _LIST_KEEPS
    ]
    for row, share in zip(items, shares, strict=True):
        if len(check_detail_text(row)) <= share:
            continue
        whole = copy.deepcopy(row)
        for cap, keep in trials:
            _cut_row(whole, row, cap, keep)
            if len(check_detail_text(row)) <= share:
                break
        row["clipped"] = True
        row["next"] = {
            "tool": "get_issue_work_context",
            "arguments": {"issue_id": row["issue"]["id"]},
        }


def _lapsed_leases(conn: sqlite3.Connection, issue_ids: list[int]) -> dict[int, dict]:
    """The expired lease row on each ready issue, if any. Every lease here is
    lapsed by construction (a live one makes the issue not ready)."""
    if not issue_ids:
        return {}
    placeholders = ",".join("?" for _ in issue_ids)
    rows = conn.execute(
        "SELECT l.issue_id, l.holder_id, u.name AS holder_name, l.expires_at "
        "FROM issue_leases l JOIN users u ON u.id = l.holder_id "
        f"WHERE l.issue_id IN ({placeholders})",
        issue_ids,
    ).fetchall()
    return {
        int(row["issue_id"]): {
            "holder_id": int(row["holder_id"]),
            "holder_name": row["holder_name"],
            "expired_at": row["expires_at"],
        }
        for row in rows
    }
