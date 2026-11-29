"""Audited approval decisions and policy writes.

Split out of ``core/approvals.py``, which still owns the gate and the reads.
These four functions are the durable writes: each one commits the row change
and its activity event in one transaction. The three operator writes refuse
with a transport-neutral kind rather than an HTTP status; ``open_request``
records a refused agent's ask and does not refuse.
"""

from __future__ import annotations

import sqlite3

from athena.core import activity, db, users
from athena.core.approvals import (
    ACTION_KINDS,
    VERB_APPROVED,
    VERB_POLICY_CLEARED,
    VERB_POLICY_SET,
    VERB_CONSUMED,
    VERB_REJECTED,
    VERB_REQUESTED,
    VERB_SENT_BACK,
    ApprovalRequest,
    get_request,
    is_gated,
    live_request,
)


class ApprovalDecisionError(Exception):
    """A decision or policy write could not be applied.

    ``kind`` is the closed vocabulary adapters map to a status. The command
    does not know which transport is asking.
    """

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


#: What an operator can answer a pending request with. ``send_back`` is "not
#: yet" (Q3): a rejection, with a note, that the requester may ask again.
DECISIONS = ("approve", "reject", "send_back")
_DECISION_VERBS = {
    "approve": VERB_APPROVED,
    "reject": VERB_REJECTED,
    "send_back": VERB_SENT_BACK,
}


def _refuse_own_gate(actor_id: int, target_user_id: int) -> None:
    if actor_id == target_user_id:
        raise ApprovalDecisionError(
            "forbidden", "you cannot change your own approval policy"
        )


def decide(
    conn: sqlite3.Connection,
    *,
    actor_id: int,
    request_id: int,
    decision: str,
    note: str | None = None,
) -> ApprovalRequest:
    """Approve, reject or send back a pending request atomically with its audit
    event. Sending back settles the request as rejected and marks it
    ``ask_again``: the requester's next attempt is answered with the note once,
    and the one after it asks afresh (:func:`deliver_sent_back`).

    Only a *pending* request can be decided: re-deciding a settled one raises
    rather than silently flipping an answer the agent may already have acted on.

    Deciding is human-only, and this command enforces it (D13): a decider that is
    an agent account is refused whatever its role, and so is a decider who is the
    requester. The caller still owns the admin gate; the human-only rule is here
    so no transport can skip it. A refusal writes nothing, not even an event.
    """
    if decision not in DECISIONS:
        raise ApprovalDecisionError(
            "invalid", "decision must be 'approve', 'reject' or 'send_back'"
        )
    if decision == "send_back" and not (note or "").strip():
        # "Not yet" with nothing to do first is a rejection the agent cannot
        # act on: the note is the answer.
        raise ApprovalDecisionError(
            "invalid", "send_back needs a note saying what to do before asking again"
        )
    with db.transaction(conn, immediate=True):
        decider = users.get_user(conn, actor_id)
        if decider is None or decider["is_agent"]:
            raise ApprovalDecisionError(
                "forbidden", "approvals are decided by a human; agent accounts cannot"
            )
        request = get_request(conn, request_id)
        if request is None:
            raise ApprovalDecisionError("not_found", "no such approval request")
        if request.requested_by == actor_id:
            raise ApprovalDecisionError(
                "forbidden", "you cannot decide your own approval request"
            )
        if request.state != "pending":
            raise ApprovalDecisionError(
                "conflict", f"approval request is already {request.state}"
            )
        state = "approved" if decision == "approve" else "rejected"
        conn.execute(
            "UPDATE approval_requests SET state = ?, decided_by = ?, "
            "decided_at = datetime('now'), decision_note = ?, ask_again = ? "
            "WHERE id = ?",
            (state, actor_id, note, int(decision == "send_back"), request_id),
        )
        activity.record(
            conn,
            actor_id=actor_id,
            verb=_DECISION_VERBS[decision],
            target_kind=request.target_kind,
            target_id=request.target_id,
            # A requester waits on this event. For a request sent back it says
            # where the note is, so the wait's answer is enough to act on.
            detail=f"{request.action_kind} (approval #{request_id})"
            + (
                "; the note answers the requester's next attempt and is on its desk"
                if decision == "send_back"
                else ""
            ),
            commit=False,
        )
        decided = get_request(conn, request_id)
        assert decided is not None
        return decided


def set_policy(
    conn: sqlite3.Connection, *, actor_id: int, target_user_id: int, action_kind: str
) -> bool:
    """Gate an action kind for a user, atomically with its audit event. Returns
    False when already gated (idempotent, records nothing). Raises ValueError for
    an unknown action kind — the vocabulary is closed on purpose. Refuses with
    ``forbidden`` when the target is the actor: no account sets its own gate."""
    if action_kind not in ACTION_KINDS:
        raise ValueError(
            f"action_kind must be one of: {', '.join(sorted(ACTION_KINDS))}"
        )
    _refuse_own_gate(actor_id, target_user_id)
    with db.transaction(conn, immediate=True):
        if is_gated(conn, target_user_id, action_kind):
            return False
        conn.execute(
            "INSERT INTO agent_approval_policies (user_id, action_kind, set_by) "
            "VALUES (?, ?, ?)",
            (target_user_id, action_kind, actor_id),
        )
        activity.record(
            conn,
            actor_id=actor_id,
            verb=VERB_POLICY_SET,
            target_kind="user",
            target_id=target_user_id,
            detail=action_kind,
            commit=False,
        )
        return True


def clear_policy(
    conn: sqlite3.Connection, *, actor_id: int, target_user_id: int, action_kind: str
) -> bool:
    """Ungate an action kind for a user, atomically with its audit event. Returns
    False when it was not gated (idempotent, records nothing). Refuses with
    ``forbidden`` when the target is the actor: a gated account cannot ungate
    itself."""
    _refuse_own_gate(actor_id, target_user_id)
    with db.transaction(conn, immediate=True):
        if not is_gated(conn, target_user_id, action_kind):
            return False
        conn.execute(
            "DELETE FROM agent_approval_policies WHERE user_id = ? AND action_kind = ?",
            (target_user_id, action_kind),
        )
        activity.record(
            conn,
            actor_id=actor_id,
            verb=VERB_POLICY_CLEARED,
            target_kind="user",
            target_id=target_user_id,
            detail=action_kind,
            commit=False,
        )
        return True


def open_request(
    conn: sqlite3.Connection,
    *,
    actor_id: int,
    action_kind: str,
    target_kind: str,
    target_id: int,
    run_id: str | None,
) -> ApprovalRequest:
    """Record (or return) the pending ask for a refused gated action.

    The app's ``ApprovalRequired`` handler calls this for every transport.
    Called AFTER the refused command's transaction unwound, on the freed
    connection — a row written inside it would roll back with the refusal.
    Idempotent by the live partial unique index: an agent retrying while it waits
    re-reads its existing ask instead of flooding the operator's queue.
    """
    with db.transaction(conn, immediate=True):
        existing = live_request(
            conn,
            user_id=actor_id,
            action_kind=action_kind,
            target_kind=target_kind,
            target_id=target_id,
        )
        if existing is not None:
            return existing
        cursor = conn.execute(
            "INSERT INTO approval_requests "
            "(action_kind, target_kind, target_id, requested_by, run_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (action_kind, target_kind, target_id, actor_id, run_id),
        )
        request_id = cursor.lastrowid
        assert request_id is not None
        activity.record(
            conn,
            actor_id=actor_id,
            verb=VERB_REQUESTED,
            target_kind=target_kind,
            target_id=target_id,
            detail=f"{action_kind} (approval #{request_id})",
            commit=False,
        )
        created = get_request(conn, request_id)
        assert created is not None
        return created


def deliver_sent_back(conn: sqlite3.Connection, request: ApprovalRequest) -> None:
    """Record that a sent-back request's answer reached its requester (Q3.2).

    Called by the transport that just answered ``approval_sent_back``, AFTER
    the refused command's transaction unwound, on a freed connection, for the
    reason :func:`open_request` is. From here the gate asks afresh: the next
    attempt at the same intent opens a new pending request. Idempotent, and a
    no-op for a plain rejection, which is never spent: that answer is final.

    Bookkeeping like an approval's consumption: in the trail, in nobody's
    inbox."""
    if not request.sent_back:
        return
    with db.transaction(conn, immediate=True):
        cursor = conn.execute(
            "UPDATE approval_requests SET consumed_at = datetime('now') "
            "WHERE id = ? AND state = 'rejected' AND ask_again = 1 "
            "AND consumed_at IS NULL",
            (request.id,),
        )
        if cursor.rowcount != 1:
            return
        activity.record(
            conn,
            actor_id=request.requested_by,
            verb=VERB_CONSUMED,
            target_kind=request.target_kind,
            target_id=request.target_id,
            detail=f"{request.action_kind} (approval #{request.id}, sent back: read)",
            commit=False,
            notify=False,
        )
