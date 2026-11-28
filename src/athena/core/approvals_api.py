"""The approvals REST API — the operator's decision queue.

Approvals are core (any module's gated action lands here), so this lives in
`core/` next to the state it serves, matching `users_api` / `tokens_api`.

The queue is admin-only: deciding an approval is an operator authority, and the
listing names who wanted to do what to which target. A gated agent does not read
this surface — it learns its answer from retrying the write.
"""

from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, field_validator

from athena.core.request_models import RequestBody
from athena.core import approval_commands, approvals, users
from athena.core.ids import RowIdPath
from athena.core.deps import get_conn
from athena.core.identity import admin_actor, require_admin
from athena.core.refusals import Refusal

router = APIRouter(prefix="/approvals", tags=["core"])

# Adapter-owned translation of command-error kinds (the transport decides).
STATUS_BY_KIND: dict[str, int] = {
    "not_found": 404,
    "invalid": 422,
    "conflict": 409,
    "forbidden": 403,
    "unauthorized": 401,
}
CODE_BY_KIND: dict[str, str] = {
    "not_found": "not_found",
    "invalid": "validation_error",
    "conflict": "conflict",
    "forbidden": "forbidden",
    "unauthorized": "unauthenticated",
}


class ApprovalOut(BaseModel):
    id: int
    action_kind: str
    target_kind: str
    target_id: int
    requested_by: int
    run_id: str | None = None
    state: str
    decided_by: int | None = None
    decided_at: str | None = None
    decision_note: str | None = None
    consumed_at: str | None = None
    created_at: str
    ask_again: bool = Field(
        default=False,
        description=(
            "true on a request that was sent back: rejected, with a note, and "
            "the requester may ask again once it has read the note "
            "(consumed_at records that)"
        ),
    )


#: The states a decision produces, accepted as the decision itself (AD13,
#: D35): an operator who reads `state: "approved"` and sends it back is not
#: refused for the tense.
_DECISION_ALIASES = {"approved": "approve", "rejected": "reject"}


class ApprovalDecision(RequestBody):
    decision: Literal["approve", "reject", "send_back"] = Field(
        description=(
            "approve; reject, which is permanent for this exact intent; or "
            'send_back, "not yet": needs a note, and the requester may ask '
            "again after doing what it says"
        )
    )
    note: str | None = None

    @field_validator("decision", mode="before")
    @classmethod
    def _accept_the_state_name(cls, value: object) -> object:
        return _DECISION_ALIASES.get(value, value) if isinstance(value, str) else value


class ApprovalPolicyUpdate(RequestBody):
    action_kind: str


def decide_for_actor(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    request_id: int,
    decision: str,
    note: str | None,
) -> dict:
    """The single HTTP-facing approval-decision adapter.

    Browser and REST transports share both the admin gate and the legacy
    command-error translation here. The domain owner still performs the one
    atomic decision plus audit event and owns the human-only rule (no agent
    account, and never the requester, decides); callers cannot reproduce either.
    """
    if actor is None:
        raise Refusal(
            status_code=401, detail="authentication required", code="unauthenticated"
        )
    actor = require_admin(actor)
    try:
        decided = approval_commands.decide(
            conn,
            actor_id=actor["id"],
            request_id=request_id,
            decision=decision,
            note=note,
        )
    except approval_commands.ApprovalDecisionError as exc:
        raise Refusal(
            status_code=STATUS_BY_KIND[exc.kind],
            detail=exc.detail,
            code=CODE_BY_KIND[exc.kind],
        ) from exc
    return decided.public()


@router.get("", response_model=list[ApprovalOut])
def index(
    response: Response,
    state: Literal["pending", "approved", "rejected"] | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    actor: dict = Depends(admin_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict]:
    """The operator's approval queue — pending first, then newest.

    This is a steer-by-exception surface: `?state=pending` is the list of
    decisions actually waiting on a human. Admin-only and never cached, because
    each row names an actor and a target."""
    response.headers["Cache-Control"] = "private, no-store"
    return [
        request.public()
        for request in approvals.list_requests(conn, state=state, limit=limit)
    ]


@router.get("/{request_id}", response_model=ApprovalOut)
def show(
    request_id: RowIdPath,
    response: Response,
    actor: dict = Depends(admin_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    response.headers["Cache-Control"] = "private, no-store"
    request = approvals.get_request(conn, request_id)
    if request is None:
        raise Refusal(
            status_code=404, detail="no such approval request", code="not_found"
        )
    return request.public()


@router.post("/{request_id}/decision", response_model=ApprovalOut)
def decide(
    request_id: RowIdPath,
    payload: ApprovalDecision,
    actor: dict = Depends(admin_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Approve or reject a pending request, atomically with its audit event.

    Approving does NOT perform the action: it opens the gate for exactly one
    retry by the original requester against the same target. The agent's retry
    re-validates everything — visibility, scope, the blocked-close policy, its
    budget, and any `If-Match` — so an approval authorizes an intent, never a
    stored side effect. Deciding an already-settled request is a 409 rather than
    a silent flip of an answer the agent may have acted on."""
    return decide_for_actor(
        conn,
        actor=actor,
        request_id=request_id,
        decision=payload.decision,
        note=payload.note,
    )


@router.get("/policies/{user_id}", response_model=list[str])
def read_policy(
    user_id: RowIdPath,
    actor: dict = Depends(admin_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[str]:
    """Which action kinds require approval for this user (empty = ungated)."""
    if users.get_user(conn, user_id) is None:
        raise Refusal(status_code=404, detail="no such user", code="not_found")
    return approvals.gated_kinds(conn, user_id)


@router.put("/policies/{user_id}", response_model=list[str])
def set_policy(
    user_id: RowIdPath,
    payload: ApprovalPolicyUpdate,
    actor: dict = Depends(admin_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[str]:
    """Gate an action kind for a user. Idempotent; the vocabulary is closed, so an
    unknown action kind is a 422 rather than a silently inert policy."""
    if users.get_user(conn, user_id) is None:
        raise Refusal(status_code=404, detail="no such user", code="not_found")
    try:
        approval_commands.set_policy(
            conn,
            actor_id=actor["id"],
            target_user_id=user_id,
            action_kind=payload.action_kind,
        )
    except approval_commands.ApprovalDecisionError as exc:
        raise Refusal(
            status_code=STATUS_BY_KIND[exc.kind],
            detail=exc.detail,
            code=CODE_BY_KIND[exc.kind],
        ) from exc
    except ValueError as exc:
        raise Refusal(
            status_code=422, detail=str(exc), code="validation_error"
        ) from exc
    return approvals.gated_kinds(conn, user_id)


@router.delete("/policies/{user_id}/{action_kind}", response_model=list[str])
def clear_policy(
    user_id: RowIdPath,
    action_kind: str,
    actor: dict = Depends(admin_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[str]:
    """Ungate an action kind for a user. Idempotent. An account cannot ungate
    itself: that is a 403 from the command, whatever the caller's role."""
    if users.get_user(conn, user_id) is None:
        raise Refusal(status_code=404, detail="no such user", code="not_found")
    try:
        approval_commands.clear_policy(
            conn,
            actor_id=actor["id"],
            target_user_id=user_id,
            action_kind=action_kind,
        )
    except approval_commands.ApprovalDecisionError as exc:
        raise Refusal(
            status_code=STATUS_BY_KIND[exc.kind],
            detail=exc.detail,
            code=CODE_BY_KIND[exc.kind],
        ) from exc
    return approvals.gated_kinds(conn, user_id)
