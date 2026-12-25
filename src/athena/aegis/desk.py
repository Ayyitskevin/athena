"""The Desk: one bounded read that orients an agent for a session.

An agent starting work has had to discover its own situation through five or
six calls — whoami, the delegation inbox, the run-control inbox, notifications,
its budget, its leases — each with different bounds and none of them saying
what changed while it was away. That is a lot of ceremony before any work
happens, and a fresh context continuing someone else's run had no single place
to look at all.

The desk is that place: **who you are, what is asked of you, what you are
holding, and what has changed since you last looked.** It is the "open your
inbox in the morning" habit, made available in one call.

**It composes, it does not compute.** Every lane calls the reader that already
owns that surface, with THIS actor's visibility applied — the run-control
inbox, the delegation list, the worker registry, the notification inbox, the
lease table's own holder read. So the desk cannot show an agent anything the
owning surface would not, and it cannot disagree with the page or tool that
owns each number. Nothing here is a second source of truth.

**What the desk is not** (docs/DESK.md carries the full list):

- Not a lock, a lease, or a queue. Seeing work here reserves nothing; two
  agents can read the same desk contents at the same instant.
- Not a liveness or health claim. A control that is "open" is a request nobody
  has answered; a worker's kill state is what the worker last reported.
- Not a delivery guarantee. ``events_since_cursor`` counts what is visible to
  this actor right now, capped, and the cursor moves only when the agent says
  it has drained.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import sqlite3

from athena import config
from athena.aegis import (
    claim_handoffs,
    delegations,
    issue_activity,
    leases,
    notification_state,
    office,
    ready_queue,
    review_request_projection,
    run_state,
    work_progress,
)
from athena.core import (
    agent_notebook,
    approvals,
    authorship,
    budgets,
    db,
    desk_cursors,
    fleet_roster,
    identity,
    notifications,
)
from athena.core import clock, packet_time, run_control_commands, run_controls, workers
from athena.core.desk_cursors import DESK_CURSOR

SCHEMA = "athena.agent_desk.v2"

#: The desk is a summary, so every lane is short on purpose: enough to decide
#: what to do next, never a page of history. The owning surface is one call
#: away when a lane's total says there is more.
CONTROLS_LIMIT = 20
DELEGATIONS_LIMIT = 20
LEASES_LIMIT = 20
HANDOFFS_LIMIT = 20
QUESTIONS_LIMIT = 5
#: How many of an answered question's replies its answerer's desk shows: the
#: newest, which is the answer; ``replies_total`` says when there are more.
ANSWER_REPLIES = 1
WORKER_STOPS_LIMIT = 50
NOTIFICATIONS_LIMIT = 10

#: How far the "what changed" counter will count before it stops counting. An
#: exact five-figure backlog is noise; "500+, drain from here" is the number an
#: agent can act on. When this bites the projection says so rather than
#: reporting a precise-looking total it did not compute.
EVENTS_SINCE_CAP = 500

#: The fixed explanations the desk's own lanes carry. Each is identical on every
#: read, so the answer glossary (aegis/answer_glossary.py) serves them once and
#: a lean desk (athena.agent_desk.v3) omits them (AD2, D29).
#: Wording matches RUN_CONTROLS.md: a control is a recorded request, and "open"
#: means nobody has answered it yet.
RUN_CONTROLS_MEANING = "asked of you and not yet answered"
WORKER_KILL_MEANING = (
    "the operator asked these workers to stop; Athena cannot "
    "signal a process, so honoring it is yours to do"
)
CLAIM_HANDOFFS_MEANING = "context handed to you that you have not acknowledged"
WORK_PROTOCOL = {
    "claim_one_issue": True,
    "do_not_touch_other_work": True,
    "complete_does_not_close_issue": True,
    "meaning": (
        "The desk is orientation, not a lock. Claim at most one "
        "issue. Do not edit files another active lease has fenced. "
        "complete_claim releases the lease only."
    ),
}
WAITING_ON_MEANING = (
    "issues you delegated that are waiting on their delegate: "
    + work_progress.UNCLAIMED_DELEGATIONS_MEANING
)
LEASES_MEANING = (
    "`items` are the issues you hold at this read; `active` is "
    "the clock's verdict, not a stored state, and `total` "
    "counts the same instant. `lapsed` are leases the clock "
    "already released, including done issues (`issue_done`). "
    "These are your own residual rows, not active possession. "
    "`lapsed_total` counts them before the shared `limit`; "
    "`lapsed_clipped` says whether rows are omitted. "
    "`lapsed_oldest_expires_at` is null when empty or clipped "
    "(unknown when clipped); total/clipped distinguish these cases. "
    "Claim order does not establish oldest expiry. "
    "Holders settle their own rows deliberately with complete_claim "
    "and the observed generation; an admin alone settles another "
    "actor's expired row, by generation. Reading changes nothing. "
    "complete_claim releases the "
    "lease and does not mark the issue done. declared_paths is "
    "the optional file fence. path_fence: rooted (a catalog root, "
    "not a verified location), lexical, root unknown (no catalog), "
    "unresolved (conflicts conservatively) or issue_only (no files)."
)


def _last_run(conn: sqlite3.Connection, user_id: int) -> dict | None:
    """The run of this account's newest run-tagged event, and when it wrote.

    One seek of the run-tagged rows' own index (0102). Down the account's
    whole trail it stopped at once for a seat and never for the operator,
    whose events carry no run (M8 of docs/plans/archive/MEASURED_SPEC.md)."""
    row = conn.execute(
        "SELECT run_id, created_at FROM activity "
        "INDEXED BY idx_activity_actor_run "
        "WHERE actor_id = ? AND run_id IS NOT NULL AND imported_at IS NULL "
        "ORDER BY id DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if row is None:
        return None
    return {"run_id": row["run_id"], "last_write_at": row["created_at"]}


def _events_since(
    conn: sqlite3.Connection, *, actor: dict, after_id: int | None
) -> tuple[int | None, bool]:
    """How many visible events sit past this actor's cursor, and whether the
    count hit its ceiling. ``(None, False)`` when no cursor is set — never a
    zero, which would read as "nothing new" to an agent that has never looked.

    The visibility gate is the feeds' own: the desk counts exactly the events
    ``GET /events`` would hand this actor, so the number and the drain agree.
    """
    if after_id is None:
        return None, False
    from athena.core import access

    gate, params = access.event_visibility_clause(conn, actor, alias="a")
    where = f"a.id > ?{f' AND {gate}' if gate else ''}"
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM (SELECT a.id FROM activity a "
        f"JOIN users u ON u.id = a.actor_id WHERE {where} LIMIT ?)",
        [after_id, *params, EVENTS_SINCE_CAP + 1],
    ).fetchone()
    count = int(row["n"])
    if count > EVENTS_SINCE_CAP:
        return EVENTS_SINCE_CAP, True
    return count, False


def latest_visible_event_id(conn: sqlite3.Connection, *, actor: dict) -> int | None:
    """The newest event id this actor can see — the value a fully-drained
    reader would advance its cursor to. Null on an empty (or fully hidden)
    trail, which is the honest answer: there is nothing to acknowledge.

    Asked one visibility arm at a time, as the event feed asks (H1). The arms
    are disjoint on ``target_kind``, so each walks ``idx_activity_kind_id``
    newest first and stops at its first visible event; the answer is the
    largest of those four ids, which is the id the single OR-joined predicate
    gives. Asked as ``MAX`` over that OR, SQLite read every event of every
    kind and ran the gate on each, on every desk read. Ungated (an admin), the
    plain ``MAX`` is answered from the end of the rowid index.

    Each arm names its index, so a database with statistics plans it the same
    way. The bound is the caller's newest visible event of each kind: a caller
    whose newest events of a kind are hidden (a seat in a workspace that went
    private around it) still walks past every hidden one, as the OR-joined
    read did."""
    from athena.core import access

    arms = access.event_visibility_arms(conn, actor, alias="a")
    if arms is None:
        row = conn.execute(
            "SELECT MAX(a.id) AS m FROM activity a NOT INDEXED "
            "CROSS JOIN users u ON u.id = a.actor_id"
        ).fetchone()
    else:
        newest = " UNION ALL ".join(
            "SELECT * FROM (SELECT a.id FROM activity a "
            "INDEXED BY idx_activity_kind_id "
            f"CROSS JOIN users u ON u.id = a.actor_id WHERE {clause} "
            "ORDER BY a.id DESC LIMIT 1)"
            for _kind, clause, _params in arms
        )
        row = conn.execute(
            f"SELECT MAX(id) AS m FROM ({newest})",
            [param for _kind, _clause, params in arms for param in params],
        ).fetchone()
    return None if row is None or row["m"] is None else int(row["m"])


def build_desk(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    now: datetime | None = None,
) -> dict:
    """Compose every lane at one database snapshot and observation instant."""
    with db.transaction(conn):
        return _build_desk(
            conn, actor=actor, now=now if now is not None else clock.now()
        )


def _build_desk(conn: sqlite3.Connection, *, actor: dict, now: datetime) -> dict:
    """This actor's desk: identity, asks, work, signals, cursor.

    Every lane is the owning surface's own read with this actor's visibility,
    bounded, and carrying its own total so a clipped list never implies it is
    the whole story.
    """
    user_id = int(actor["id"])
    is_agent = bool(actor.get("is_agent"))

    budget = budgets.observed(conn, user_id)
    scopes = actor.get("_token_scopes")

    # --- asks: what someone has asked of me and not had answered ------------
    open_controls = run_control_commands.readable_controls(
        conn, actor=actor, state="open", limit=CONTROLS_LIMIT, now=now
    )
    # Workers are an agent concept; a human actor has none, and asking the
    # registry for a human's workers would be a query with no meaning.
    unanswered_workers, stop_total = (
        workers.unanswered_page(
            conn, agent_id=user_id, limit=WORKER_STOPS_LIMIT, now=now
        )
        if is_agent
        else ([], 0)
    )

    # --- work: what I am holding -------------------------------------------
    inbox = delegations.list_delegations(
        conn, actor, viewer=actor, limit=DELEGATIONS_LIMIT
    )
    # "Held" has to be true: this lane is what the clock still says is yours.
    # The rows the clock already released are their own list below, because a
    # lapsed lease is a different thing to do (renew it, or clear it) than a
    # live one — not a footnote on the same list.
    # Capture the default once: expiry must not put one possession in both
    # lanes or make the total/embedded office disagree with the held list.
    lease_now = now
    held = leases.active_leases_held_by(
        conn, holder_id=user_id, limit=LEASES_LIMIT, now=lease_now
    )
    lapsed, lapsed_total = leases.lapsed_leases_held_by(
        conn, holder_id=user_id, limit=LEASES_LIMIT, now=lease_now
    )
    # Holding is not working: beside each held lease, my own last recorded work on
    # that issue. A check-in or renewal never resets it; none recorded is "unknown".
    held_work = work_progress.last_work_at(
        conn, [(int(lease["issue_id"]), user_id) for lease in held]
    )
    for lease in held:
        lease["progress"] = work_progress.progress_for(
            held_work.get((int(lease["issue_id"]), user_id)), now=lease_now
        )
    # The other side of a hand-off: what I delegated that nobody picked up.
    waiting_on = work_progress.unclaimed_delegations(
        conn,
        actor=actor,
        delegator_id=user_id,
        now=lease_now,
        limit=DELEGATIONS_LIMIT,
    )
    # Filter visible asks across all live possessions before applying their own
    # bound; the held-work display window is not the universe of handoffs.
    handoffs = claim_handoffs.open_handoffs_for_holder(
        conn, actor=actor, now=lease_now, limit=HANDOFFS_LIMIT
    )

    review_requests = review_request_projection.visible_requests(
        conn, actor=actor, lane="desk", scope_id=user_id, now=lease_now
    )
    # The ready lane and what the rule holds back from it, from one evaluation
    # of the ready rule (H3): the same rows the two lanes' own reads give at
    # this instant, without asking the rule once per lane and per total.
    ready, not_offered = ready_queue.build_lanes(
        conn,
        actor=actor,
        now=lease_now,
        limit=ready_queue.READY_LIMIT,
        not_offered_limit=run_state.LANE_LIMIT,
    )

    # Finished by another account and left open for you (E5.1), with what its
    # check reads (M6).
    to_check = ready_queue.build_to_check(conn, actor=actor, now=lease_now)

    # --- signals: what changed while I was away ------------------------------
    cursor = desk_cursors.get_cursor(conn, user_id=user_id, name=DESK_CURSOR)
    after_id = None if cursor is None else int(cursor["after_id"])
    since_count, since_capped = _events_since(conn, actor=actor, after_id=after_id)

    desk = {
        "schema": SCHEMA,
        "identity": {
            "id": user_id,
            "name": actor.get("name"),
            "email": actor.get("email"),
            "role": actor.get("role"),
            "is_agent": is_agent,
            "paused": actor.get("paused_at") is not None,
            # None means the credential is not scope-limited (a session), which
            # is a different fact from an empty scope set.
            "scopes": None if scopes is None else sorted(scopes),
            "budget": None if budget is None else budget.public(),
            "approval_required": approvals.gated_kinds(conn, user_id),
            "is_admin": identity.is_admin(actor),
            # None when this account is not a declared fleet seat. Same slug
            # as Buzz / systemd / drift-check when it is.
            "seat_slug": fleet_roster.seat_slug_for_email(conn, actor.get("email")),
            # Your notebook page: id, last edit and a bounded excerpt, or null
            # when you have none yet (POST /desk/notebook creates it; this read
            # never does).
            "notebook": agent_notebook.desk_lane(conn, actor),
            # Your newest write tagged with a run (AD10, D32), or null: the
            # run to continue with ATHENA_RUN_ID or begin_run, so one agent's
            # work on one slice stays on one run across processes.
            "last_run": _last_run(conn, user_id),
        },
        "asks": {
            # Present when empty, like every other lane (A13): an absent lane
            # reads as "no such thing", not "nothing asked of you".
            "review_requests": review_requests
            if review_requests is not None
            else review_request_projection.empty_lane("desk"),
            "run_controls": {
                "items": open_controls,
                "limit": CONTROLS_LIMIT,
                "clipped": len(open_controls) == CONTROLS_LIMIT,
                "meaning": RUN_CONTROLS_MEANING,
            },
            "worker_kill_requests": {
                "items": [
                    {
                        "worker_id": worker["id"],
                        "worker_key": worker["worker_key"],
                        "kill_state": worker["kill_state"],
                        "kill_requested_at": worker["kill_requested_at"],
                        "last_reported_at": worker["last_seen_at"],
                        "reporting_state": worker["reporting_state"],
                    }
                    for worker in unanswered_workers
                ],
                "total": stop_total,
                "limit": WORKER_STOPS_LIMIT,
                "clipped": stop_total > len(unanswered_workers),
                "meaning": WORKER_KILL_MEANING,
            },
            "claim_handoffs": {
                "items": handoffs["items"],
                "limit": HANDOFFS_LIMIT,
                "clipped": handoffs["clipped"],
                "meaning": CLAIM_HANDOFFS_MEANING,
            },
            # Questions you can answer (AD5): another account's open blocking
            # question on an issue you created, delegated or are assigned to.
            "questions": _questions_for_me(conn, actor=actor, now=lease_now),
            # The approval queue, on the desk of whoever decides it (P3).
            **(
                {"approvals": _approvals_for_me(conn)}
                if identity.is_admin(actor)
                else {}
            ),
        },
        "work": {
            "protocol": dict(WORK_PROTOCOL),
            "delegations": {
                "items": inbox.get("items", []),
                "limit": DELEGATIONS_LIMIT,
                # The inbox pages by offset rather than reporting a total, so
                # the desk repeats its own honesty rather than inventing a
                # count it would have to query for separately.
                "has_more": bool(inbox.get("has_more")),
                "next_offset": inbox.get("next_offset"),
            },
            # What I could claim next, in claim order, with its own total. The
            # same rule as the is:ready atom and claim_next_ready.
            "ready": ready,
            # My own open asks: blocking questions nobody resumed and pending
            # approvals. So an agent sees what it already asked, not re-asks.
            "waiting_on_operator": run_state.waiting_on_operator(
                conn, actor=actor, now=lease_now, not_offered=not_offered
            ),
            # Finished by another account and left open for you (E5.1).
            "to_check": to_check,
            # Its other side: what was checked or sent back this week (P2).
            "checked": ready_queue.build_checked(conn, actor=actor, now=lease_now),
            # Finished underneath, waiting on you to close (Q4.1).
            "sub_issues_done": work_progress.sub_issues_done(
                conn, actor=actor, owner_id=user_id
            ),
            # Yours, and waiting on another issue (E4.3).
            "blocked": ready_queue.build_blocked(conn, actor=actor, now=lease_now),
            "waiting_on": {
                "items": waiting_on["items"],
                "total": waiting_on["visible_total"],
                "limit": DELEGATIONS_LIMIT,
                "clipped": waiting_on["clipped"],
                "older_than_hours": waiting_on["older_than_hours"],
                "meaning": WAITING_ON_MEANING,
            },
            "leases": {
                "items": held,
                "total": leases.count_active_leases_held_by(
                    conn, holder_id=user_id, now=lease_now
                ),
                "limit": LEASES_LIMIT,
                "lapsed": lapsed,
                "lapsed_total": lapsed_total,
                "lapsed_clipped": lapsed_total > len(lapsed),
                "lapsed_oldest_expires_at": (
                    min((row["expires_at"] for row in lapsed), default=None)
                    if lapsed_total == len(lapsed)
                    else None
                ),
                "meaning": LEASES_MEANING,
            },
        },
        "signals": {
            "unread_notifications": notifications.unread_count(
                conn, user_id, actor=actor
            ),
            # Each target's newest notice of a comment says what was said
            # (D97): the desk's preview answers "does this ask anything of
            # me" without a read of the thread.
            "notifications": notification_state.with_comments(
                conn,
                notifications.list_notifications(
                    conn,
                    user_id,
                    unread_only=True,
                    limit=NOTIFICATIONS_LIMIT,
                    actor=actor,
                ),
            ),
            # Null (not zero) when no cursor is set: "never looked" is not
            # "nothing new".
            "events_since_cursor": since_count,
            "events_since_cursor_capped": since_capped,
            # Where a fully-drained reader would advance to. Drain GET /events
            # from `cursor.after_id`, then acknowledge this.
            "latest_visible_event_id": latest_visible_event_id(conn, actor=actor),
        },
        "office": office.build_office(
            conn,
            actor=actor,
            now=lease_now,
            inbox_items=inbox.get("items") or [],
        ),
        "cursor": cursor,
    }
    _mark_authors(conn, desk, actor)
    # Each to-check row's report, criteria and commits within its share of
    # the lane (M6), counted as sent: with their authors.
    ready_queue.fit_to_check(to_check)
    # The first moves, from this same snapshot (AD4), ahead of every lane.
    moves = next_moves(
        desk,
        now=now,
        ended=leases.ended_issues(conn, [int(lease["issue_id"]) for lease in held]),
    )
    if not moves:
        moves = [
            _idle_move(
                desk,
                unassigned=ready_queue.unassigned_total(conn, actor=actor, now=now),
            )
        ]
    return {"schema": desk["schema"], "next": moves, **desk}


#: How many pending approvals an administrator's desk shows (P3).
APPROVALS_LIMIT = 10
APPROVALS_MEANING = (
    "the approval queue: actions an agent asked to take that wait on an "
    "administrator's decision, oldest first. Each row is the request's id, "
    "action_kind, target and requester; list_approvals reads what each asks "
    "about, and decide_approval decides it (approve, reject, or send_back "
    "with a note). Present on an administrator's desk only, so an absent "
    "lane on a lean desk means none is pending."
)


def _approvals_for_me(conn: sqlite3.Connection) -> dict:
    """The pending approvals, for an administrator, who decides them (P3).

    In the measured runs the operator called ``list_approvals`` in nearly
    every session (5 a run), because its desk, the read meant to say what
    waits on it, never named the approval queue; no approval was pending in
    any of them. The queue is the whole fleet's, as ``list_approvals`` reads
    it for an administrator."""
    pending, total = approvals.pending_page(conn, limit=APPROVALS_LIMIT)
    names = {
        int(row["id"]): row["name"]
        for row in conn.execute(
            "SELECT id, name FROM users WHERE id IN "
            f"({','.join('?' for _ in pending) or 'NULL'})",
            [request.requested_by for request in pending],
        )
    }
    return {
        "items": [
            {
                "id": request.id,
                "action_kind": request.action_kind,
                "target": {"kind": request.target_kind, "id": request.target_id},
                "requested_by": {
                    "id": request.requested_by,
                    "name": names.get(request.requested_by),
                },
                "requested_at": request.created_at,
            }
            for request in pending
        ],
        "total": total,
        "limit": APPROVALS_LIMIT,
        "clipped": total > len(pending),
        "meaning": APPROVALS_MEANING,
    }


def _questions_for_me(conn: sqlite3.Connection, *, actor: dict, now: datetime) -> dict:
    """Open blocking questions another account asked on an issue this actor
    created, delegated or is assigned to (AD5, D30), oldest first: the
    accounts that can answer one. An admin also reads the questions no account
    but the asker could answer. Each unanswered one names the call that answers
    it; one another account has answered is marked ``answered`` and names none
    (D87): the asker resumes its handoff once it has read the answer. It
    carries the newest reply (``replies``, as the ready lane's open handoff
    does, and ``replies_total``): in the measured runs the operator, who
    starts each check-in with no memory of the last, opened the thread of
    each question marked answered to read what it had answered."""
    lane = run_state.open_questions(
        conn,
        actor=actor,
        answerable_by=int(actor["id"]),
        # A question only its asker could answer goes to the operator (AD5).
        operator_fallback=identity.is_admin(actor),
        now=now,
        limit=QUESTIONS_LIMIT,
        # Answered by anyone but its asker, it waits on the asker (D87): an
        # operator who answered read it still asked of them, next move and all.
        with_answers=True,
        any_answerer=True,
    )
    for item in lane["items"]:
        # Marked only when answered, so an unanswered row reads as it did.
        if item.pop("answered"):
            item["answered"] = True
            handoff = claim_handoffs.get_open_handoff(conn, item["issue"]["id"])
            if (
                handoff is not None
                and handoff["handoff_token"] == item["handoff_token"]
                and handoff.get("replies")
            ):
                item["replies"] = handoff["replies"][:ANSWER_REPLIES]
                item["replies_total"] = handoff["replies_total"]
        else:
            item["next"] = {
                "tool": "comment_on_issue",
                "arguments": {"issue_id": item["issue"]["id"]},
            }
    return {
        "items": lane["items"],
        "total": lane["total"],
        "limit": QUESTIONS_LIMIT,
        "clipped": lane["clipped"],
    }


#: How many first moves the desk names (AD4).
NEXT_LIMIT = 5
#: A lease this close to its expiry is renewed before anything else is begun.
NEXT_RENEW_WITHIN_SECONDS = 600


def next_moves(desk: dict, *, now: datetime, ended: Mapping[int, str]) -> list[dict]:
    """At most :data:`NEXT_LIMIT` first moves, each ``{why, tool, arguments}``,
    ordered by the fixed rule docs/DESK.md states (AD4): a kill request, an
    unanswered run control, a handoff to resume, your own question that has an
    answer (Q5.2), an own lease expiring within ten minutes or already lapsed,
    a question asked of you, a review request, a claim you hold (R1.1), work
    another account completed and left open for you (E5.1), an issue of yours
    whose every sub-issue is done (Q4.1), then the first ready issue. Empty when
    the desk asks nothing: :func:`_idle_move` is the move then. ``ended`` names
    the held issues that are closed or archived, and which: nothing is left to
    go on with there, so the move is to put the lease down.

    Advice from a snapshot, never a reservation: each call makes its own
    checks. ``why`` holds fixed words, ids and closed vocabulary only, never a
    peer's text. A move with no tool (a kill request: Athena cannot signal a
    process) names none."""
    asks, work = desk["asks"], desk["work"]
    moves: list[dict] = []

    def add(why: str, tool: str | None, arguments: dict) -> None:
        moves.append({"why": why, "tool": tool, "arguments": arguments})

    for worker in asks["worker_kill_requests"]["items"]:
        add(
            f"the operator asked worker #{worker['worker_id']} to stop; stop the "
            "process yourself (Athena cannot signal it)",
            None,
            {},
        )
    for control in asks["run_controls"]["items"]:
        if control.get("state") != run_controls.STATE_ACKNOWLEDGED:
            add(
                f"an unanswered {control['kind']} run control #{control['id']}",
                "acknowledge_run_control",
                {"control_id": control["id"]},
            )
        else:
            # Acknowledged is a receipt, not an answer: the move that settles it
            # is complete (or decline). A fresh-context completion carries a
            # handoff, every other kind a summary of what you did.
            fresh = control["kind"] == run_controls.KIND_REQUEST_FRESH_CONTEXT
            add(
                f"run control #{control['id']} ({control['kind']}) is acknowledged; "
                f"complete it with {'a handoff' if fresh else 'a summary of what you did'}",
                "complete_run_control",
                {"control_id": control["id"]},
            )
    held = {lease["issue_id"]: lease for lease in work["leases"]["items"]}
    ready_tags = {
        item["issue"]["id"]: item["issue_etag"]
        for item in work["ready"]["items"]
        if item.get("issue_etag")
    }
    for handoff in asks["claim_handoffs"]["items"]:
        lease = held.get(handoff["issue_id"])
        add(
            f"context handed to you on issue #{handoff['issue_id']}, which you hold",
            "resume_claim_handoff",
            {
                "issue_id": handoff["issue_id"],
                "handoff_token": handoff["handoff_token"],
                "generation": None if lease is None else lease["generation"],
            },
        )
    for item in work["waiting_on_operator"]["items"]:
        # A request of yours the operator sent back (Q3): no tool to name, the
        # call to make again is the one that was refused. The note is in the
        # lane; a `why` never carries a person's words.
        if item["kind"] == "approval" and item.get("sent_back"):
            add(
                f"the operator sent back your request ({item['action_kind']}) on "
                f"{item['target_kind']} #{item['target_id']}: do what the note in "
                "work.waiting_on_operator asks, then make the call again",
                None,
                {},
            )
        # Your own question, answered by another account since (Q5.2): it waits
        # on you now. The answer lifted the ready rule's hold, so the issue is
        # in the ready lane with its tag and the replies, and the claim that
        # takes it resumes your handoff and answers with them (D91): the move
        # is that claim. It named the work context, and in the measured runs
        # a seat read it (6.5 to 9.5 KB) before each such claim, which then
        # answered with the work again. An issue the lane does not show
        # (held, blocked, past the lane's limit) is still read first.
        if item["kind"] == "question" and item.get("answered"):
            number = item["issue"]["id"]
            tag = ready_tags.get(number)
            if tag is None:
                add(
                    f"your question on issue #{number} has an answer",
                    "get_issue_work_context",
                    {"issue_id": number},
                )
            else:
                add(
                    f"your question on issue #{number} has an answer: this "
                    "claim takes the issue again, resumes your handoff and "
                    "answers with the replies",
                    "claim_issue",
                    {"issue_id": number, "if_match": tag},
                )
    going_on = [
        lease for lease in work["leases"]["items"] if lease["issue_id"] not in ended
    ]
    for lease in work["leases"]["items"]:
        if lease["issue_id"] in ended:
            add(
                f"issue #{lease['issue_id']} is {ended[lease['issue_id']]} and you "
                "still hold it: stop "
                "work on it and put your lease down",
                "complete_claim",
                {"issue_id": lease["issue_id"], "generation": lease["generation"]},
            )
    for lease in going_on:
        # The desk's own clock read: the answer's expires_in_seconds is stamped
        # later, from this same instant.
        seconds = packet_time.seconds_until(lease.get("expires_at"), now=now)
        if seconds is not None and seconds <= NEXT_RENEW_WITHIN_SECONDS:
            add(
                f"your lease on issue #{lease['issue_id']} expires in {seconds}s",
                "claim_issue",
                {"issue_id": lease["issue_id"], "generation": lease["generation"]},
            )
    for lease in work["leases"]["lapsed"]:
        if lease.get("issue_done"):
            add(
                f"your lease on issue #{lease['issue_id']} lapsed; clear it",
                "complete_claim",
                {"issue_id": lease["issue_id"], "generation": lease["generation"]},
            )
            continue
        # The issue is still open, so it is ready again and the holder was most
        # likely cut off mid-work. "Clear it" was the trap here: clearing is a
        # completion, a completion is not offered back to its completer, and a
        # seat that came back from an outage cleared its row as told and was
        # then answered nothing_ready for its own unfinished issue (the
        # acceptance run of docs/plans/archive/CONVERSATION_SPEC.md). A claim replaces
        # the lapsed row, so going on needs no clearing.
        add(
            f"your lease on issue #{lease['issue_id']} lapsed and the issue is "
            "still open: read it and claim_issue again to go on, or "
            "complete_claim to put it down",
            "get_issue_work_context",
            {"issue_id": lease["issue_id"]},
        )
    for request in asks.get("approvals", {}).get("items", []):
        # Fixed words, ids and the closed action vocabulary: never a name.
        add(
            f"approval #{request['id']} waits on your decision: "
            f"{request['action_kind']} on {request['target']['kind']} "
            f"#{request['target']['id']}, asked by account "
            f"#{request['requested_by']['id']}: read it with list_approvals, "
            "then decide it",
            "decide_approval",
            {"request_id": request["id"]},
        )
    for question in asks.get("questions", {}).get("items", []):
        if question.get("answered"):
            continue  # answered: it waits on its asker now (D87)
        add(
            f"a question asked of you on issue #{question['issue']['id']}",
            "comment_on_issue",
            {"issue_id": question["issue"]["id"]},
        )
    reviews = asks["review_requests"] or {}
    for request in reviews.get("items", []):
        if request.get("status") == "requested":
            add(
                f"a review requested of you on issue #{request['review_issue_id']}",
                "get_issue_work_context",
                {"issue_id": request["review_issue_id"]},
            )
    for lease in going_on:
        # What you hold is yours to go on with (R1.1). A session that started
        # with no memory, holding a lease its dead predecessor took, read
        # "nothing is asked of you and nothing is ready" here and was sent to
        # wait on its own claim. A lease inside its renewal window already has
        # its move above.
        seconds = packet_time.seconds_until(lease.get("expires_at"), now=now)
        if seconds is None or seconds > NEXT_RENEW_WITHIN_SECONDS:
            add(
                f"you hold issue #{lease['issue_id']}: read it and go on, or put "
                "it down with yield_claim or complete_claim",
                "get_issue_work_context",
                {"issue_id": lease["issue_id"]},
            )
    for item in work["to_check"]["items"]:
        # Finished and left open is asked of whoever answers for it (E5.1):
        # three slices waited on a conductor whose desk said nothing did. What
        # the forge's CI said of it is part of the check (O6).
        ci = item.get("ci")
        said = (
            "" if ci is None else f"; its CI says {ci['state']} on {ci['commit'][:12]}"
        )
        # A row that is whole is what the check reads (M6): what the issue
        # asked, what its completer reported or said, and its commits. The
        # move is the check itself, a comment. In the measured runs the
        # operator read each finished issue with two calls before it, and
        # went on doing so while the row carried only a report, because most
        # completions were filed without one.
        whole = not item.get("clipped")
        here = (
            "; what it asked and what was said of it are in work.to_check"
            if whole
            else ""
        )
        if item.get("closed"):
            # Closed by its completer, which is not a check of it (D85).
            what = (
                f"another account completed and closed issue #{item['issue']['id']}"
                f"{said}{here}: check it, then comment that it is checked or "
                "reopen it with what is missing"
            )
        else:
            what = (
                f"another account completed issue #{item['issue']['id']} and left "
                f"it open for you{said}{here}: check it, then close it or comment "
                "what is missing"
            )
        add(
            what,
            "comment_on_issue" if whole else "get_issue_work_context",
            {"issue_id": item["issue"]["id"]},
        )
    for item in work["sub_issues_done"]["items"]:
        add(
            f"every sub-issue of issue #{item['issue']['id']} is done; check it "
            "and close it",
            "get_issue_work_context",
            {"issue_id": item["issue"]["id"]},
        )
    if work["ready"]["items"]:
        add("an issue you could claim now", "claim_next_ready", {})
    return moves[:NEXT_LIMIT]


def _idle_move(desk: dict, *, unassigned: int) -> dict:
    """The one move of a desk that asks nothing: wait_for_events, on the first
    blocker of an issue of yours that waits on one (E4.3), or on everything; and
    that there is no need to stay (R1.2).

    The wait starts at the reader's cursor, or, with none set, at the newest
    event this snapshot saw. The desk already says how things stand, so a wait
    from 0 only replayed the whole trail, page by page, before it waited.
    """
    work = desk["work"]
    cursor = desk.get("cursor")
    after = (
        int(desk["signals"]["latest_visible_event_id"] or 0)
        if cursor is None
        else int(cursor["after_id"])
    )
    # Work left lying is named on every idle desk: most of it is finished, and
    # only a reader can tell which.
    quiet = work["waiting_on_operator"]["not_offered"].get("quiet_total", 0)
    lying = (
        f"; {quiet} issue{'s' if quiet != 1 else ''} you could claim "
        f"{'are' if quiet != 1 else 'is'} not offered, because nothing has happened "
        f"there for {config.READY_QUIET_DAYS} days "
        "(search_work q=is:quiet): close what is finished, comment "
        "on what is still wanted"
        if quiet
        else ""
    )
    for item in work["blocked"]["items"]:
        if item["blocked_by"]:
            # Wait on the blocker itself (E4.3): two seats polled the whole
            # feed and read verbs to learn when the issue before theirs closed.
            mine, blocker = item["issue"]["id"], item["blocked_by"][0]["id"]
            return {
                "why": f"issue #{mine} of yours waits on issue #{blocker}{lying}: wait "
                "here, or end the session (the desk keeps what arrives)",
                "tool": "wait_for_events",
                "arguments": {"kind": "issue", "target": blocker, "after": after},
            }
    # What the empty lanes cover (P2, P3): at its last check-in the measured
    # operator read every issue's thread to learn that each completion had been
    # checked, and it called list_approvals in every session because its desk
    # never said there were none.
    checked = work["checked"]["total"]
    settled = (
        f"; the {checked} completion{'s' if checked != 1 else ''} you answer for "
        f"from the last 7 days {'have' if checked != 1 else 'has'} each been "
        "answered (work.checked)"
        if checked
        else ""
    )
    covered = (
        " (no approval, question or finished work waits on you)"
        if "approvals" in desk["asks"]
        else ""
    )
    # An empty queue beside work nobody was given is not a finished one.
    unowned = (
        f"; {unassigned} open issue{'s' if unassigned != 1 else ''} you can see "
        f"{'have' if unassigned != 1 else 'has'} no assignee or delegate, which the "
        "operator hands out"
        if unassigned
        else ""
    )
    return {
        "why": f"nothing is asked of you{covered} and nothing is ready{settled}"
        f"{unowned}{lying}: wait, or end the session (the desk keeps what arrives)",
        "tool": "wait_for_events",
        "arguments": {"after": after},
    }


def _mark_authors(conn: sqlite3.Connection, desk: dict, actor: dict) -> None:
    """Give every desk object that holds another account's words its
    ``authored_by`` (core/authorship.py), as this actor may see it: each issue
    a lane names (its title, and a delegated issue's body), each blocking
    question and run control (its asker), and the notebook (its current
    version's editor). Claim handoffs and notifications carry theirs from their
    own reads."""
    work, office_lane = desk["work"], desk["office"]
    waiting = work["waiting_on_operator"]
    issue_refs: list[dict] = []
    for item in work["delegations"]["items"]:
        issue_refs.append(item["issue"])
        issue_refs.extend(item.get("visible_open_blockers") or [])
    issue_refs.extend(item["issue"] for item in work["ready"]["items"])
    issue_refs.extend(item["issue"] for item in waiting["items"] if "issue" in item)
    issue_refs.extend(item["issue"] for item in waiting["not_offered"]["items"])
    issue_refs.extend(item["issue"] for item in work["waiting_on"]["items"])
    issue_refs.extend(item["issue"] for item in work["sub_issues_done"]["items"])
    issue_refs.extend(item["issue"] for item in work["to_check"]["items"])
    issue_refs.extend(item["issue"] for item in work["checked"]["items"])
    for item in work["blocked"]["items"]:
        issue_refs.append(item["issue"])
        issue_refs.extend(item["blocked_by"])
    asked_of_me = desk["asks"]["questions"]["items"]
    issue_refs.extend(item["issue"] for item in asked_of_me)
    for overlap in office_lane["fence_overlaps"]:
        issue_refs.extend((overlap["your_issue"], overlap["issue"]))
    seats = [office_lane[key] for key in ("chair", "next_to_sit") if office_lane[key]]
    if office_lane["chair"]:
        issue_refs.extend(office_lane["chair"]["blocked_by"])
    authors = issue_activity.issue_text_authors(
        conn,
        [ref["id"] for ref in issue_refs] + [seat["issue_id"] for seat in seats],
        actor=actor,
    )
    for ref in issue_refs:
        ref[authorship.KEY] = authors[ref["id"]]
    for seat in seats:
        seat[authorship.KEY] = authors[seat["issue_id"]]
    questions = [item for item in waiting["items"] if item["kind"] == "question"]
    questions += asked_of_me
    askers = authorship.accounts(conn, (item["asked_by"]["id"] for item in questions))
    for item in questions:
        item[authorship.KEY] = askers.get(item["asked_by"]["id"])
    # A sent-back request's note is its decider's words.
    sent_back = [item for item in waiting["items"] if item.get("sent_back")]
    deciders = authorship.accounts(
        conn, (item["decided_by"]["id"] for item in sent_back)
    )
    for item in sent_back:
        item[authorship.KEY] = deciders.get(item["decided_by"]["id"])
    # A to-check row's report and note are its completer's words (M6): each,
    # and each result and evidence item in the report, says so, as every desk
    # object that holds another account's text does. The row's body is its
    # issue's, stamped with the issue ref above.
    completers = authorship.accounts(
        conn,
        (item["completed_by"]["id"] for item in work["to_check"]["items"]),
    )
    mine = authorship.accounts(conn, [int(actor["id"])]).get(int(actor["id"]))
    for item in work["to_check"]["items"]:
        author = completers.get(item["completed_by"]["id"])
        if "note" in item:
            item["note"][authorship.KEY] = author
        for comment in item.get("yours", []):
            comment[authorship.KEY] = mine
        report = item.get("report")
        if report is None:
            continue
        report[authorship.KEY] = author
        for name in ("results", "evidence"):
            for entry in report.get(name, []):
                entry[authorship.KEY] = author
    # A checked row's answer, its text included, is its answerer's (P2).
    answerers = authorship.accounts(
        conn, (item["answer"]["by"]["id"] for item in work["checked"]["items"])
    )
    for item in work["checked"]["items"]:
        item["answer"][authorship.KEY] = answerers.get(item["answer"]["by"]["id"])
    # An open control's payload is its requester's; nobody has settled it, so
    # its result_summary is still empty.
    authorship.stamp(conn, desk["asks"]["run_controls"]["items"], id_key="requested_by")
    notebook = desk["identity"]["notebook"]
    if notebook is not None:
        notebook[authorship.KEY] = authorship.page_authors(conn, [notebook["page_id"]])[
            notebook["page_id"]
        ]
