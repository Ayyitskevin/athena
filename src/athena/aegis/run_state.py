"""One derived state per run, read from facts Athena already stores.

A run is an agent's run id (the ``X-Athena-Run`` its writes carry). Its state is
computed at read time from rows that already exist — the activity trail, the
check-in table, open claim handoffs and pending approvals — and is never stored:

``awaiting_input``
    The run asked a human something that is still open: it yielded a claim with
    a blocking question nobody has resumed, or it raised an approval that is still
    pending.
``complete``
    The run's latest claim act was ``complete_claim`` and it holds no live lease
    it claimed under this run.
``active``
    The run recorded real work — the progress view's closed work-verb list
    (``work_progress.SUBSTANTIVE_WORK_VERBS``) — within ``ACTIVE_WINDOW_MINUTES``.
``pinging``
    Only check-ins within that window: the run says it is alive, and nothing it
    did is on the trail.
``stale``
    None of those.

**Precedence is that order, and it is the point.** An open question outranks
everything, so a run that asked and kept typing still reads as waiting on a
human. A check-in can only ever produce ``pinging``: no heartbeat, however
frequent, makes a run ``active`` or clears a question. Only recorded work makes a
run active, and only an answer (a resumed handoff, a decided approval) clears
``awaiting_input``.

**Nothing enforces a response time.** These states say who is waiting on whom;
they set no deadline and change nothing.

A claim with no run id (an untagged claim) is its own run: its facts are the
holder's, scoped to that issue, and it has no check-ins to read.

Read-only. Visibility applies wherever rows are listed (questions lanes, the
ranked queue); a run's state for a claim is shown on surfaces that already gate
that claim.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import sqlite3
from typing import Literal

from athena.aegis import leases, ready_queue, work_progress
from athena.core import access, clock

#: A run that recorded real work within this window is moving. Thirty minutes is
#: one default lease (``leases.DEFAULT_LEASE_SECONDS``): a run that holds work for
#: a whole default lease without recording any of it is not visibly moving, and
#: check-ins alone in that time read as ``pinging``.
ACTIVE_WINDOW_MINUTES = 30

RunState = Literal["awaiting_input", "complete", "active", "pinging", "stale"]
STATES: tuple[RunState, ...] = (
    "awaiting_input",
    "complete",
    "active",
    "pinging",
    "stale",
)

#: Each lane here is a short list with its own total.
LANE_LIMIT = 20

#: What the desk's ``work.waiting_on_operator`` lane means. The answer glossary
#: (aegis/answer_glossary.py) serves it once; a lean desk omits it.
WAITING_ON_OPERATOR_MEANING = (
    "what you asked a human and is still open: your blocking questions "
    "nobody has resumed and your pending approvals, oldest first. Nothing "
    "enforces a response time; do not re-ask what is already here. A "
    "question marked `answered` waits on you. An approval marked `sent_back` "
    'was answered "not yet": do what `decision_note` asks, then make the '
    "call again. "
    "`not_offered` lists work the ready lane holds back from you until "
    "another account answers, or because it has gone quiet, with the reason."
)

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"
_CLAIM_ACTS = ("claimed", "lease_renewed", "claim_completed", "claim_yielded")
_WORK_PLACEHOLDERS = ",".join("?" for _ in work_progress.SUBSTANTIVE_WORK_VERBS)
_ACT_PLACEHOLDERS = ",".join("?" for _ in _CLAIM_ACTS)
MEANING = (
    "derived at read time: awaiting_input (an open blocking question or pending "
    "approval from this run) > complete (latest claim act was complete_claim) > "
    f"active (recorded work in {ACTIVE_WINDOW_MINUTES} min) > pinging (check-ins "
    "only in that window) > stale. A check-in never makes a run active. Nothing "
    "enforces a response time."
)


def _now(now: datetime | None) -> datetime:
    current = clock.now() if now is None else now
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(UTC)


def _stamp(moment: datetime) -> str:
    return moment.strftime(_TS_FORMAT)


def derive_state(
    *,
    awaiting: bool,
    completed: bool,
    last_work_at: str | None,
    last_checkin_at: str | None,
    now: datetime,
) -> tuple[RunState, list[str]]:
    """The state and the facts that decided it, by the fixed precedence."""
    window_start = _stamp(_now(now) - timedelta(minutes=ACTIVE_WINDOW_MINUTES))
    if awaiting:
        return "awaiting_input", ["open_question_or_approval"]
    if completed:
        return "complete", ["latest_claim_act_completed"]
    if last_work_at is not None and last_work_at >= window_start:
        return "active", ["work_in_window"]
    if last_checkin_at is not None and last_checkin_at >= window_start:
        return "pinging", ["checkin_only_in_window"]
    return "stale", ["nothing_in_window"]


def _scope_sql(
    alias: str, *, run_id: str | None, issue_id: int | None
) -> tuple[str, list]:
    if run_id is not None:
        return f"{alias}.run_id = ?", [run_id]
    return f"{alias}.target_kind = 'issue' AND {alias}.target_id = ?", [issue_id]


def _scope_index(run_id: str | None) -> str:
    """The index a run's own trail is read down: the run's events
    (``idx_activity_run``), or for an untagged claim the issue's
    (``idx_activity_target``). Named, because without statistics SQLite chose
    ``idx_activity_kind_id`` for the run's newest work and walked every issue
    event in the workspace (12 ms a claim at a year; M8 of
    docs/plans/archive/MEASURED_SPEC.md), and the holder's whole trail for its newest
    claim act."""
    return "idx_activity_run" if run_id is not None else "idx_activity_target"


def _facts(
    conn: sqlite3.Connection,
    *,
    agent_id: int,
    run_id: str | None,
    issue_id: int | None,
    now: datetime,
) -> dict:
    """Every fact the state reads, for one run (or one untagged claim). Native
    activity only: imported history never moves a run's state.

    Each read is bounded by what the run did, never by the trail: the run's
    (or the claim's issue's) own events down a named index, its check-in by
    key, the open handoffs, the pending approvals and the holder's live
    leases. tests/test_operator_page_reads.py holds the plans, with and
    without statistics."""
    scope, scope_params = _scope_sql("a", run_id=run_id, issue_id=issue_id)
    trail = f"activity a INDEXED BY {_scope_index(run_id)}"
    work = conn.execute(
        f"SELECT MAX(a.created_at) AS at FROM {trail} "
        "WHERE a.actor_id = ? AND a.imported_at IS NULL AND a.target_kind = 'issue' "
        f"AND a.verb IN ({_WORK_PLACEHOLDERS}) AND {scope}",
        [agent_id, *work_progress.SUBSTANTIVE_WORK_VERBS, *scope_params],
    ).fetchone()["at"]
    last_act = conn.execute(
        f"SELECT a.verb FROM {trail} "
        "WHERE a.actor_id = ? AND a.imported_at IS NULL "
        f"AND a.verb IN ({_ACT_PLACEHOLDERS}) AND {scope} "
        "ORDER BY a.id DESC LIMIT 1",
        [agent_id, *_CLAIM_ACTS, *scope_params],
    ).fetchone()
    checkin = None
    if run_id is not None:
        row = conn.execute(
            "SELECT last_seen_at FROM agent_run_checkins "
            "WHERE agent_id = ? AND run_id = ?",
            (agent_id, run_id),
        ).fetchone()
        checkin = None if row is None else row["last_seen_at"]
    yscope, yparams = _scope_sql("ye", run_id=run_id, issue_id=issue_id)
    questions = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM issue_claim_handoffs h "
            "JOIN activity ye ON ye.id = h.yield_event_id "
            "WHERE h.resume_event_id IS NULL AND ye.imported_at IS NULL "
            "AND ye.actor_id = ? AND COALESCE(h.blocking_question, '') != '' "
            f"AND {yscope}",
            [agent_id, *yparams],
        ).fetchone()["n"]
    )
    approval_params: list[object]
    if run_id is not None:
        approval_scope, approval_params = "run_id = ?", [run_id]
    else:
        approval_scope = "target_kind = 'issue' AND target_id = ?"
        approval_params = [issue_id]
    approvals_pending = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM approval_requests "
            f"WHERE state = 'pending' AND requested_by = ? AND {approval_scope}",
            [agent_id, *approval_params],
        ).fetchone()["n"]
    )
    # A live lease claimed (or renewed) under this run means the run is holding
    # work again, whatever it completed before.
    holding = False
    if last_act is not None and last_act["verb"] == "claim_completed":
        hscope, hparams = _scope_sql("ca", run_id=run_id, issue_id=issue_id)
        # Timestamps can coincide across possessions. Resolve the current
        # generation's newest native event before testing its run, so a renewal
        # under another run also supersedes this run's earlier association.
        holding = (
            conn.execute(
                "SELECT 1 FROM issue_leases l JOIN activity ca ON ca.id = ("
                "SELECT candidate.id FROM activity candidate "
                "WHERE candidate.target_kind = 'issue' "
                "AND candidate.target_id = l.issue_id "
                "AND candidate.actor_id = l.holder_id "
                "AND candidate.imported_at IS NULL "
                "AND candidate.verb IN ('claimed', 'lease_renewed') "
                "AND candidate.detail GLOB ('generation ' || l.generation || '; *') "
                "ORDER BY candidate.id DESC LIMIT 1) "
                f"WHERE l.holder_id = ? AND l.expires_at > ? AND {hscope} LIMIT 1",
                [agent_id, _stamp(now), *hparams],
            ).fetchone()
            is not None
        )
    return {
        "last_work_at": work,
        "last_claim_act": None if last_act is None else last_act["verb"],
        "last_checkin_at": checkin,
        "open_questions": questions,
        "pending_approvals": approvals_pending,
        "completed": (
            last_act is not None
            and last_act["verb"] == "claim_completed"
            and not holding
        ),
    }


def _block(
    facts: dict, *, scope: str, now: datetime, completed: bool | None = None
) -> dict:
    done = facts["completed"] if completed is None else completed
    state, reasons = derive_state(
        awaiting=facts["open_questions"] > 0 or facts["pending_approvals"] > 0,
        completed=done,
        last_work_at=facts["last_work_at"],
        last_checkin_at=facts["last_checkin_at"],
        now=now,
    )
    return {
        "state": state,
        "reasons": reasons,
        "scope": scope,
        "window_minutes": ACTIVE_WINDOW_MINUTES,
        "last_work_at": facts["last_work_at"],
        "last_checkin_at": facts["last_checkin_at"],
        "open_questions": facts["open_questions"],
        "pending_approvals": facts["pending_approvals"],
        "meaning": MEANING,
    }


def state_for_run(
    conn: sqlite3.Connection,
    *,
    agent_id: int,
    run_id: str,
    now: datetime | None = None,
) -> dict:
    """The state of one run (agent + run id)."""
    current = _now(now)
    facts = _facts(conn, agent_id=agent_id, run_id=run_id, issue_id=None, now=current)
    return _block(facts, scope="run", now=current)


def state_for_claim(
    conn: sqlite3.Connection,
    *,
    holder_id: int,
    run_id: str | None,
    issue_id: int,
    now: datetime | None = None,
) -> dict:
    """The state shown beside a held claim: its run's state when the claim is
    tagged, else the untagged claim's own (holder, issue) facts. A claim that is
    still held is never ``complete`` — completing it releases the lease."""
    current = _now(now)
    facts = _facts(
        conn, agent_id=holder_id, run_id=run_id, issue_id=issue_id, now=current
    )
    return _block(
        facts,
        scope="run" if run_id is not None else "claim",
        now=current,
        completed=False,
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


def _age(stamp: str | None, now: datetime) -> int | None:
    if stamp is None:
        return None
    then = datetime.strptime(stamp, _TS_FORMAT).replace(tzinfo=UTC)
    return max(0, int((now - then).total_seconds()))


_ANSWER_VERB_LIST = ", ".join(f"'{verb}'" for verb in ready_queue.ANSWER_VERBS)


def _first_asked_sql() -> str:
    """When a question was first asked (R4.2 of docs/plans/archive/RECOVERY_SPEC.md).

    An asker that resumes its own unanswered question and yields it again
    makes a new handoff, and the time shown moved forward with it: a question
    twelve minutes old read as new. While no other account has acted on the
    issue, the question's time is that of the asker's first ``needs_input``
    yield since the last such act. Native rows only, on both reads: an imported
    row is neither a yield nor an answer. Aliases ``h`` (the open handoff) and
    ``ye`` (its yield)."""
    return (
        "(CASE WHEN h.reason != 'needs_input' THEN ye.created_at ELSE COALESCE(("
        "SELECT MIN(fe.created_at) FROM issue_claim_handoffs fh "
        "JOIN activity fe ON fe.id = fh.yield_event_id "
        "WHERE fh.issue_id = h.issue_id AND fh.reason = 'needs_input' "
        "AND fe.actor_id = ye.actor_id AND fe.imported_at IS NULL "
        "AND fe.id <= ye.id AND fe.id > COALESCE(("
        "SELECT MAX(ae.id) FROM activity ae WHERE ae.target_kind = 'issue' "
        "AND ae.target_id = h.issue_id AND ae.actor_id != ye.actor_id "
        f"AND ae.verb IN ({_ANSWER_VERB_LIST}) AND ae.imported_at IS NULL "
        "AND ae.id < ye.id), 0)), ye.created_at) END)"
    )


def open_questions(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    asked_by: int | None = None,
    answerable_by: int | None = None,
    operator_fallback: bool = False,
    now: datetime | None = None,
    limit: int = LANE_LIMIT,
    with_answers: bool = False,
    any_answerer: bool = False,
) -> dict:
    """Open blocking questions — yielded claims nobody has resumed — oldest first,
    on issues this actor can see. ``asked_by`` narrows to one asker (a desk).
    Count and rows apply the same visibility. Read-only. ``actor=None`` is the
    admin-only attention rollup's caller contract and sees every project.

    ``with_answers`` is the operator's view (U7). It marks a ``needs_input``
    question ``answered`` when a person (a non-agent account) other than the
    asker has answered the issue since the question, by the ready lane's answer
    verbs (``ready_queue.answered_sql`` with ``humans_only``), and adds
    ``answered_total``. The asker commenting again after that answer restates
    the question, so it waits on the operator again. Another agent's comment or
    claim answers nothing here, and a ``blocked`` yield is never marked: its
    question is about the work, not a reply the agent awaits. An answered
    question is still open (only a resume closes it), but it waits on the agent,
    not on the operator. Off by default.

    ``any_answerer`` (with ``with_answers``) is the asker's own view (Q5.2): any
    other account's answer counts, an agent's included, which is the rule that
    puts the issue back in the ready lane. The asker reads ``answered`` to know
    its question waits on it now.

    ``answerable_by`` is the other side of a desk (AD5, D30): questions asked by
    someone else on issues that account created, delegated or is assigned to,
    the accounts that can answer them.

    ``operator_fallback`` (an admin reader) adds the questions no account but
    the asker could answer that way: the asker created the issue, or nobody
    did, it is assigned to the asker or nobody, and only the asker added a
    contributor. Without it such a question reached no desk at all."""
    current = _now(now)
    vis_sql, vis_params = ("", []) if actor is None else _visibility(conn, actor)
    asker_sql = "" if asked_by is None else " AND ye.actor_id = ?"
    asker_params: list[object] = [] if asked_by is None else [asked_by]
    if answerable_by is not None:
        orphan_sql = (
            " OR (COALESCE(i.created_by, ye.actor_id) = ye.actor_id "
            "AND COALESCE(i.assignee_id, ye.actor_id) = ye.actor_id "
            "AND NOT EXISTS (SELECT 1 FROM issue_contributors oc "
            "WHERE oc.issue_id = h.issue_id AND oc.added_by != ye.actor_id))"
            if operator_fallback
            else ""
        )
        asker_sql += (
            " AND ye.actor_id != ? AND (i.created_by = ? OR i.assignee_id = ? "
            "OR EXISTS (SELECT 1 FROM issue_contributors ic "
            f"WHERE ic.issue_id = h.issue_id AND ic.added_by = ?){orphan_sql})"
        )
        asker_params += [answerable_by] * 4
        # A question on an issue the reader holds is a handoff it resumes, and
        # the desk lists that under asks.claim_handoffs already.
        asker_sql += (
            " AND NOT EXISTS (SELECT 1 FROM issue_leases hl "
            "WHERE hl.issue_id = h.issue_id AND hl.holder_id = ? AND hl.expires_at > ?)"
        )
        asker_params += [answerable_by, leases.clock_stamp(current)]
    base = (
        "FROM issue_claim_handoffs h "
        "JOIN activity ye ON ye.id = h.yield_event_id "
        "JOIN users u ON u.id = ye.actor_id "
        "JOIN issues i ON i.id = h.issue_id "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "WHERE h.resume_event_id IS NULL AND ye.imported_at IS NULL "
        "AND COALESCE(h.blocking_question, '') != '' "
        f"AND i.archived_at IS NULL{asker_sql}{vis_sql}"
    )
    params = [*asker_params, *vis_params]
    if with_answers:
        # The question's moment is its yield, or the asker's latest native
        # comment on the issue after it, whichever is newer: a follow-up
        # ("still blocked") restates the question.
        restated = (
            "MAX(ye.id, COALESCE((SELECT MAX(qc.id) FROM activity qc "
            "WHERE qc.target_kind = 'issue' AND qc.target_id = h.issue_id "
            "AND qc.actor_id = ye.actor_id AND qc.verb = 'commented' "
            "AND qc.imported_at IS NULL), 0))"
        )
        reply, answered_params = ready_queue.answered_sql(
            issue_ref="h.issue_id",
            after_ref=restated,
            settler_ref="ye.actor_id",
            humans_only=not any_answerer,
        )
        answered = f"(h.reason = 'needs_input' AND {reply})"
        counted = conn.execute(
            f"SELECT COUNT(*) AS n, COALESCE(SUM({answered}), 0) AS answered {base}",
            [*answered_params, *params],
        ).fetchone()
        total, answered_total = int(counted["n"]), int(counted["answered"])
    else:
        answered, answered_params = "NULL", []
        total = int(
            conn.execute(f"SELECT COUNT(*) AS n {base}", params).fetchone()["n"]
        )
    rows = conn.execute(
        "SELECT h.handoff_token, h.reason, h.blocking_question, h.issue_id, "
        "ye.actor_id AS asked_by_id, u.name AS asked_by_name, ye.run_id, "
        f"{_first_asked_sql()} AS asked_at, i.title, i.project_seq, "
        "p.key AS project_key, "
        f"{answered} AS answered "
        f"{base} ORDER BY asked_at, ye.id LIMIT ?",
        [*answered_params, *params, limit],
    ).fetchall()
    items = []
    for row in rows:
        key = None
        if row["project_key"] is not None and row["project_seq"] is not None:
            key = f"{row['project_key']}-{row['project_seq']}"
        waited = _age(row["asked_at"], current)
        items.append(
            {
                "kind": "question",
                "issue": {
                    "id": int(row["issue_id"]),
                    "key": key,
                    "title": row["title"],
                },
                "asked_by": {
                    "id": int(row["asked_by_id"]),
                    "name": row["asked_by_name"],
                },
                "run_id": row["run_id"],
                "asked_at": row["asked_at"],
                "waiting_seconds": waited,
                "reason": row["reason"],
                # Untrusted advisory text from the asking agent. Rendered escaped,
                # never executed.
                "blocking_question": row["blocking_question"],
                "handoff_token": row["handoff_token"],
            }
        )
        if with_answers:
            items[-1]["answered"] = bool(row["answered"])
    lane: dict = {
        "items": items,
        "total": total,
        "limit": limit,
        "clipped": total > len(items),
        "meaning": (
            "blocking questions from yielded claims that nobody has resumed, oldest "
            "first; answered by resuming the handoff. Nothing enforces a response "
            "time."
        ),
    }
    if with_answers:
        lane["answered_total"] = answered_total
    return lane


def waiting_on_operator(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
    limit: int = LANE_LIMIT,
    not_offered: dict | None = None,
) -> dict:
    """An agent's own open asks: its unresumed blocking questions and its pending
    approvals, oldest first, with the total behind a clipped list.

    ``not_offered`` is the work the ready rule is holding back from this actor
    until someone else answers (a needs_input yield, or its own completion) or
    because it has gone quiet, with the reason for each and its own total. It is a separate list because it is a
    different fact: a question stays open until resumed, while the hold lifts on
    any answer. A caller that has already evaluated the rule at ``now`` (the
    desk, through ``ready_queue.build_lanes`` with ``limit``) passes the list in,
    so the rule is not asked again."""
    current = _now(now)
    me = int(actor["id"])
    # Each of the reader's own questions says whether another account has
    # answered it since (Q5.2): it then waits on the reader, not the operator.
    questions = open_questions(
        conn,
        actor=actor,
        asked_by=me,
        now=current,
        limit=limit,
        with_answers=True,
        any_answerer=True,
    )
    approval_total = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM approval_requests "
            "WHERE state = 'pending' AND requested_by = ?",
            (me,),
        ).fetchone()["n"]
    )
    approval_rows = conn.execute(
        "SELECT id, action_kind, target_kind, target_id, run_id, created_at "
        "FROM approval_requests WHERE state = 'pending' AND requested_by = ? "
        "ORDER BY created_at, id LIMIT ?",
        (me, limit),
    ).fetchall()
    approvals = [
        {
            "kind": "approval",
            "id": int(row["id"]),
            "action_kind": row["action_kind"],
            "target_kind": row["target_kind"],
            "target_id": row["target_id"],
            "run_id": row["run_id"],
            "asked_at": row["created_at"],
            "waiting_seconds": _age(row["created_at"], current),
        }
        for row in approval_rows
    ]
    # A request the operator sent back, whose note the requester has not yet
    # been answered with (Q3): the answer to an ask of yours, shown where you
    # look. In the acceptance run a seat made four reads looking for the note
    # before it guessed that repeating the refused call would answer it.
    # Reading it here changes nothing: the next attempt still answers it once.
    sent_back_rows = conn.execute(
        "SELECT r.id, r.action_kind, r.target_kind, r.target_id, r.run_id, "
        "r.created_at, r.decided_at, r.decision_note, r.decided_by, "
        "u.name AS decided_by_name FROM approval_requests r "
        "LEFT JOIN users u ON u.id = r.decided_by "
        "WHERE r.state = 'rejected' AND r.ask_again = 1 AND r.consumed_at IS NULL "
        "AND r.requested_by = ? ORDER BY r.created_at, r.id LIMIT ?",
        (me, limit),
    ).fetchall()
    sent_back = [
        {
            "kind": "approval",
            "id": int(row["id"]),
            "action_kind": row["action_kind"],
            "target_kind": row["target_kind"],
            "target_id": row["target_id"],
            "run_id": row["run_id"],
            "asked_at": row["created_at"],
            "waiting_seconds": _age(row["created_at"], current),
            "sent_back": True,
            "decided_at": row["decided_at"],
            "decided_by": {
                "id": int(row["decided_by"]),
                "name": row["decided_by_name"],
            },
            # The operator's words to the requester: data, shown as written.
            "decision_note": row["decision_note"],
        }
        for row in sent_back_rows
    ]
    merged = sorted(
        [*questions["items"], *approvals, *sent_back], key=lambda row: row["asked_at"]
    )[:limit]
    total = questions["total"] + approval_total + len(sent_back)
    return {
        "items": merged,
        "total": total,
        "limit": limit,
        "clipped": total > len(merged),
        "not_offered": not_offered
        if not_offered is not None
        else ready_queue.build_not_offered(conn, actor=actor, now=current, limit=limit),
        "meaning": WAITING_ON_OPERATOR_MEANING,
    }
