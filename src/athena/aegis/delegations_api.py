"""REST projection for an authenticated actor's delegated-work inbox."""

from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from athena.aegis import handoff_replies
from athena.core import authorship
from athena.core.authorship import AuthoredBy
from athena.core.packet_time import Timestamp
from athena.aegis import delegations
from athena.core import tokens
from athena.core.deps import get_conn
from athena.core.identity import ScopeDenied, current_actor, token_has_scope


router = APIRouter(prefix="/delegations", tags=["aegis"])


class DelegationSubjectOut(BaseModel):
    id: int
    name: str
    is_agent: bool


class DelegatorOut(BaseModel):
    id: int
    name: str


class LabelOut(BaseModel):
    id: int
    name: str
    color: str


class DelegatedIssueOut(BaseModel):
    id: int
    key: str | None
    title: str
    body: str
    status: str
    status_category: Literal["todo", "doing", "done"]
    # Match the canonical IssueOut boundary: legacy/imported databases may contain
    # priorities predating today's validated write vocabulary.
    priority: str
    project_id: int | None
    project_name: str | None
    assignee_id: int | None
    assignee_name: str | None
    labels: list[LabelOut]


class VisibleBlockerOut(BaseModel):
    id: int
    key: str | None
    title: str
    status: str


class ClaimHandoffEventOut(BaseModel):
    event_id: int
    actor_id: int
    actor_name: str
    created_at: Timestamp
    run_id: str | None


class ClaimHandoffOut(BaseModel):
    handoff_token: str
    issue_id: int
    lease_generation: str
    schema_version: Literal[1]
    state: Literal["awaiting_resume"]
    reason: Literal["needs_input", "blocked", "capacity"]
    note: str | None
    attempted_work: str
    evidence: list[str]
    blocking_question: str
    resume_instructions: str
    yielded: ClaimHandoffEventOut
    resumed: None
    advisory_untrusted: Literal[True]
    authored_by: AuthoredBy | None = authorship.field(authorship.HANDOFF_DESCRIPTION)
    replies: list[handoff_replies.HandoffReplyOut] | None = (
        handoff_replies.replies_field()
    )
    replies_total: int | None = handoff_replies.replies_total_field()


DelegationWarning = Literal[
    "empty_description",
    "no_accountable_assignee",
    "subject_cannot_see_issue",
    "visible_open_blockers",
    "open_claim_handoff",
]


class DelegationItemOut(BaseModel):
    issue: DelegatedIssueOut
    # The tag a claim of this issue takes (`claim_issue` with issue_etag, or
    # If-Match), so a row can be claimed without reading its issue first. The
    # row always carried it and this model dropped it (Z7); null when the
    # issue is gone. The row's fixed explanations (how to claim, what
    # completing does) stay on the desk's lane, which sends them once.
    issue_etag: str | None
    delegated_at: Timestamp
    delegated_by: DelegatorOut
    visible_to_subject: bool
    visible_open_blockers: list[VisibleBlockerOut]
    visible_open_blocker_count: int
    visible_open_blockers_truncated: bool
    open_claim_handoff: ClaimHandoffOut | None
    warnings: list[DelegationWarning]


class DelegationInboxOut(BaseModel):
    subject: DelegationSubjectOut
    items: list[DelegationItemOut]
    limit: int
    offset: int
    has_more: bool
    next_offset: int | None
    blocker_scope: Literal["visible_to_subject"]


@router.get("/me", response_model=DelegationInboxOut)
def my_delegations(
    include_closed: bool = False,
    limit: int = Query(delegations.DEFAULT_LIMIT, ge=1, le=delegations.MAX_LIMIT),
    offset: int = Query(0, ge=0, le=delegations.MAX_OFFSET),
    actor: dict = Depends(current_actor),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """List work where the current actor is a contributor.

    This is pickup context, not a claim, lease, progress report, or liveness signal.
    Blocker data is restricted to issues the same actor may see.
    """
    # Personal pickup context for ISSUE work: readable with the read scope OR
    # the issue-write scope. A least-privilege worker token (issue:write only)
    # must be able to SEE the work delegated to it, or delegation dead-ends one
    # step before pickup. A docs-only token stays refused — this inbox is Aegis
    # state, and docs:write grants nothing issue-side.
    if not (
        token_has_scope(actor, tokens.READ_SCOPE)
        or token_has_scope(actor, tokens.ISSUE_WRITE_SCOPE)
    ):
        raise ScopeDenied(actor, "read or issue:write")
    return delegations.list_delegations(
        conn,
        actor,
        include_closed=include_closed,
        limit=limit,
        offset=offset,
    )
