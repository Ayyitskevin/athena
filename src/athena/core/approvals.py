"""Human-in-the-loop approval gates — the Intervene step's "ask me first".

`VISION.md` promises the operator can "approve/reject risky actions" and steer by
exception. The only gate before this was the per-project blocked-close policy,
which can *refuse* but cannot *ask*: there was no way to say "hold that, and I'll
decide".

**Gate + retry, not deferred execution.** A gated command refuses and records a
pending request naming who wanted to do what to which target. When the operator
approves, the agent retries the same write and it succeeds, consuming the
approval. Athena deliberately does NOT serialize the agent's mutation and replay
it later on the agent's behalf — that would re-execute a stored payload under
authorization evaluated at a different moment, which is a new trust boundary
rather than a feature. Because the retry is an ordinary write, it re-validates
everything: visibility, role and scope, the blocked-close policy, the durable
budget, and any `If-Match`. An approval authorizes an **intent**, never a stored
side effect.

**Single-use.** Consuming happens inside the retry's own transaction, so an
approval can never decay into a standing permission: one approval, one action.

**Opt-in.** A user with no policy row is ungated, mirroring budgets and the
blocked-close policy. Applying migration 0063 changes nothing until an operator
gates someone.
"""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3

from athena.core import activity

# The gated vocabulary. Kept here (not in a schema CHECK) so adding a gate is a
# code change with tests, not a migration.
#
# Each kind names ONE intent, and that is load-bearing: an approval authorizes
# the intent the operator read on the ask, so two different actions must never
# share a kind — the operator would approve one thing and the agent could spend
# the approval on the other. Dispatch borrowed `issue.close` when it first
# shipped, which meant exactly that confusion; it now has its own kind.
ACTION_ISSUE_CLOSE = "issue.close"
ACTION_DISPATCH_REQUEST = "dispatch.request"
ACTION_KINDS: frozenset[str] = frozenset({ACTION_ISSUE_CLOSE, ACTION_DISPATCH_REQUEST})

VERB_REQUESTED = "approval_requested"
VERB_APPROVED = "approval_approved"
VERB_REJECTED = "approval_rejected"
VERB_SENT_BACK = "approval_sent_back"
VERB_CONSUMED = "approval_consumed"
VERB_POLICY_SET = "approval_policy_set"
VERB_POLICY_CLEARED = "approval_policy_cleared"

# The stable machine-readable code every transport echoes, so an agent branches on
# it instead of parsing prose.
APPROVAL_REQUIRED_CODE = "approval_required"
APPROVAL_REJECTED_CODE = "approval_rejected"
# "Not yet": the operator sent the request back with a note (Q3). An answer the
# agent acts on and then asks again, where a rejection is one it stops at.
APPROVAL_SENT_BACK_CODE = "approval_sent_back"


@dataclass(frozen=True)
class ApprovalRequest:
    """One recorded ask, and its decision if it has one."""

    id: int
    action_kind: str
    target_kind: str
    target_id: int
    requested_by: int
    run_id: str | None
    state: str
    decided_by: int | None
    decided_at: str | None
    decision_note: str | None
    consumed_at: str | None
    created_at: str
    #: A rejection that was sent back (0097): the intent may be asked again
    #: once this answer has been delivered to its requester.
    ask_again: bool = False

    @property
    def sent_back(self) -> bool:
        return self.state == "rejected" and self.ask_again

    def public(self) -> dict:
        return {
            "id": self.id,
            "action_kind": self.action_kind,
            "target_kind": self.target_kind,
            "target_id": self.target_id,
            "requested_by": self.requested_by,
            "run_id": self.run_id,
            "state": self.state,
            "decided_by": self.decided_by,
            "decided_at": self.decided_at,
            "decision_note": self.decision_note,
            "consumed_at": self.consumed_at,
            "created_at": self.created_at,
            "ask_again": self.ask_again,
        }


class ApprovalRequired(Exception):
    """A gated action was refused; a pending request awaits an operator decision.

    Raised INSIDE the command's transaction so the refused write rolls back whole.
    The request row itself is recorded afterwards, on the freed connection — see
    ``approval_commands.open_request`` — because anything written inside that
    transaction would roll back with it.
    """

    def __init__(
        self, *, actor_id: int, action_kind: str, target_kind: str, target_id: int
    ) -> None:
        super().__init__(f"{action_kind} requires operator approval")
        # Carried on the exception (like identity.ScopeDenied) so the app-level
        # handler can record the ask without re-resolving the request's identity.
        self.actor_id = actor_id
        self.action_kind = action_kind
        self.target_kind = target_kind
        self.target_id = target_id


class ApprovalRejected(Exception):
    """The operator explicitly rejected this exact ask. Distinct from
    :class:`ApprovalRequired` so an agent can stop retrying instead of waiting: a
    rejection is an answer, not a delay.

    A request that was sent back (``request.sent_back``) raises this too, once:
    the answer is the operator's note, and the transport says
    ``approval_sent_back``, do what it asks and make the call again. The
    transport records that delivery (``approval_commands.deliver_sent_back``),
    after which :func:`require` asks afresh."""

    def __init__(self, request: ApprovalRequest) -> None:
        note = f": {request.decision_note}" if request.decision_note else ""
        if request.sent_back:
            message = (
                f"{request.action_kind} was sent back by the operator{note}. Do "
                "what the note asks, then make this call again: it asks for "
                "approval afresh"
            )
        else:
            message = f"{request.action_kind} was rejected by the operator{note}"
        super().__init__(message)
        self.request = request

    @property
    def code(self) -> str:
        """The code every transport answers with."""
        if self.request.sent_back:
            return APPROVAL_SENT_BACK_CODE
        return APPROVAL_REJECTED_CODE


def _row(row: sqlite3.Row) -> ApprovalRequest:
    return ApprovalRequest(
        id=row["id"],
        action_kind=row["action_kind"],
        target_kind=row["target_kind"],
        target_id=row["target_id"],
        requested_by=row["requested_by"],
        run_id=row["run_id"],
        state=row["state"],
        decided_by=row["decided_by"],
        decided_at=row["decided_at"],
        decision_note=row["decision_note"],
        consumed_at=row["consumed_at"],
        created_at=row["created_at"],
        ask_again=bool(row["ask_again"]),
    )


def is_gated(conn: sqlite3.Connection, user_id: int, action_kind: str) -> bool:
    """Whether this user needs approval for this action kind (opt-in: no row = no)."""
    return (
        conn.execute(
            "SELECT 1 FROM agent_approval_policies "
            "WHERE user_id = ? AND action_kind = ?",
            (user_id, action_kind),
        ).fetchone()
        is not None
    )


def live_request(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    action_kind: str,
    target_kind: str,
    target_id: int,
) -> ApprovalRequest | None:
    """The one live (pending, or approved-and-unspent) request for this exact
    intent, or None. A partial unique index guarantees at most one."""
    row = conn.execute(
        "SELECT * FROM approval_requests "
        "WHERE requested_by = ? AND action_kind = ? AND target_kind = ? "
        "AND target_id = ? AND state != 'rejected' AND consumed_at IS NULL",
        (user_id, action_kind, target_kind, target_id),
    ).fetchone()
    return _row(row) if row else None


def _latest_rejection(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    action_kind: str,
    target_kind: str,
    target_id: int,
) -> ApprovalRequest | None:
    row = conn.execute(
        "SELECT * FROM approval_requests "
        "WHERE requested_by = ? AND action_kind = ? AND target_kind = ? "
        "AND target_id = ? AND state = 'rejected' ORDER BY id DESC LIMIT 1",
        (user_id, action_kind, target_kind, target_id),
    ).fetchone()
    return _row(row) if row else None


def would_pass(
    conn: sqlite3.Connection,
    actor: dict | None,
    *,
    action_kind: str,
    target_kind: str,
    target_id: int,
) -> bool:
    """Whether :func:`require` would let this exact intent through right now,
    asked without spending an approval or recording an ask: the actor is
    ungated, or holds an approved, unspent request for it. A surface uses this
    to avoid offering an act that would only raise an approval request (U9);
    the command still calls :func:`require` under its own transaction."""
    if actor is None or not is_gated(conn, actor["id"], action_kind):
        return True
    live = live_request(
        conn,
        user_id=actor["id"],
        action_kind=action_kind,
        target_kind=target_kind,
        target_id=target_id,
    )
    return live is not None and live.state == "approved"


def require(
    conn: sqlite3.Connection,
    actor: dict | None,
    *,
    action_kind: str,
    target_kind: str,
    target_id: int,
) -> None:
    """Open the gate for this exact intent, or refuse.

    Call INSIDE the gated command's ``db.transaction(immediate=True)``: consuming
    an approval must commit with the write it authorized, so a write that fails
    afterwards leaves the approval unspent and retryable.

    No-ops for an ungated actor (the default). Otherwise:

    * an approved, unconsumed request is **spent** here and the write proceeds;
    * an explicit rejection raises :class:`ApprovalRejected` — an answer, so the
      agent should stop rather than wait;
    * a request that was sent back raises it once, until that answer has been
      delivered (``consumed_at``); after that the intent is asked afresh;
    * anything else raises :class:`ApprovalRequired`.
    """
    if actor is None:
        return
    if not is_gated(conn, actor["id"], action_kind):
        return
    live = live_request(
        conn,
        user_id=actor["id"],
        action_kind=action_kind,
        target_kind=target_kind,
        target_id=target_id,
    )
    if live is not None and live.state == "approved":
        conn.execute(
            "UPDATE approval_requests SET consumed_at = datetime('now') WHERE id = ?",
            (live.id,),
        )
        activity.record(
            conn,
            actor_id=actor["id"],
            verb=VERB_CONSUMED,
            target_kind=target_kind,
            target_id=target_id,
            detail=f"{action_kind} (approval #{live.id})",
            commit=False,
            # Bookkeeping, not news (AD12, D34): the act it gated is its own
            # event and notifies; the consumption stays in the trail only.
            notify=False,
        )
        return
    rejected = _latest_rejection(
        conn,
        user_id=actor["id"],
        action_kind=action_kind,
        target_kind=target_kind,
        target_id=target_id,
    )
    if live is None and rejected is not None:
        delivered = rejected.sent_back and rejected.consumed_at is not None
        if not delivered:
            raise ApprovalRejected(rejected)
    raise ApprovalRequired(
        actor_id=actor["id"],
        action_kind=action_kind,
        target_kind=target_kind,
        target_id=target_id,
    )


def get_request(conn: sqlite3.Connection, request_id: int) -> ApprovalRequest | None:
    row = conn.execute(
        "SELECT * FROM approval_requests WHERE id = ?", (request_id,)
    ).fetchone()
    return _row(row) if row else None


def list_requests(
    conn: sqlite3.Connection, *, state: str | None = None, limit: int = 100
) -> list[ApprovalRequest]:
    """The operator's queue. Pending first, then newest — the shape a
    steer-by-exception surface wants."""
    limit = max(1, min(int(limit), 200))
    if state is not None:
        rows = conn.execute(
            "SELECT * FROM approval_requests WHERE state = ? ORDER BY id DESC LIMIT ?",
            (state, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM approval_requests "
            "ORDER BY (state = 'pending') DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [_row(row) for row in rows]


def oldest_pending(conn: sqlite3.Connection) -> tuple[ApprovalRequest | None, int]:
    """The longest-waiting pending ask and how many are pending in all.

    ``list_requests`` reads newest first under a cap, so its last row is not the
    oldest once the queue is longer than the cap; this reads the oldest directly.
    Read-only."""
    row = conn.execute(
        "SELECT * FROM approval_requests WHERE state = 'pending' "
        "ORDER BY created_at, id LIMIT 1"
    ).fetchone()
    total = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM approval_requests WHERE state = 'pending'"
        ).fetchone()["n"]
    )
    return (None if row is None else _row(row)), total


def pending_page(
    conn: sqlite3.Connection, *, limit: int
) -> tuple[list[ApprovalRequest], int]:
    """The oldest ``limit`` pending requests, oldest first, and how many are
    pending in all: the operator's desk lane (P3). Read-only."""
    rows = conn.execute(
        "SELECT * FROM approval_requests WHERE state = 'pending' "
        "ORDER BY created_at, id LIMIT ?",
        (max(1, int(limit)),),
    ).fetchall()
    total = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM approval_requests WHERE state = 'pending'"
        ).fetchone()["n"]
    )
    return [_row(row) for row in rows], total


def request_counts_by_requester(
    conn: sqlite3.Connection,
) -> dict[int, dict[str, int]]:
    """Per-requester approval tallies for the answerability projection.

    Counts what was ASKED and how the operator ANSWERED, grouped by the actor
    whose gated action raised the ask. One pass; the caller zero-fills."""
    rows = conn.execute(
        "SELECT requested_by, "
        "SUM(CASE WHEN state = 'pending' THEN 1 ELSE 0 END) AS pending, "
        "SUM(CASE WHEN state = 'approved' THEN 1 ELSE 0 END) AS approved, "
        "SUM(CASE WHEN state = 'rejected' THEN 1 ELSE 0 END) AS rejected "
        "FROM approval_requests GROUP BY requested_by"
    ).fetchall()
    return {
        int(row["requested_by"]): {
            "pending": int(row["pending"]),
            "approved": int(row["approved"]),
            "rejected": int(row["rejected"]),
        }
        for row in rows
    }


def gated_kinds(conn: sqlite3.Connection, user_id: int) -> list[str]:
    """Every action kind gated for this user, for the cockpit and `whoami`."""
    rows = conn.execute(
        "SELECT action_kind FROM agent_approval_policies WHERE user_id = ? "
        "ORDER BY action_kind",
        (user_id,),
    ).fetchall()
    return [row["action_kind"] for row in rows]
