"""The desk's answer, declared once: the model ``GET /desk`` is served through.

The desk composes other surfaces' reads. This module declares the desk's own
parts: its sections, each lane's envelope (its items and the bounds that say
whether the list is whole), and the rows the desk builds itself. A row that
another surface builds, and declares no model for, is carried as that surface
built it (an open object), so no shape is declared in two places; when its
surface declares one, the lane takes it. Two lanes are answers of their own as
well, and their routes are served through the same model: ``work.ready`` is
``GET /desk/ready`` and ``office`` is ``GET /office``.

Every key the desk builds must reach its reader: tests/response_fields.py
fails the suite when this model drops one. A key the builder sets only
sometimes is declared to be left out when unset, so the model never adds a
key the builder did not.
"""

from __future__ import annotations

from types import UnionType
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel, Field

from athena.core.authorship import AuthoredBy
from athena.core.packet_time import Timestamp
from athena.core.users_api import BudgetOut

#: An object another surface builds, carried as it built it.
Open = dict[str, Any]


def _absent_when_unset(description: str) -> Any:
    """A key the builder sets only sometimes: left out of the answer when
    unset. It is never null, so its schema declares no null default either."""
    return Field(
        default=None,
        exclude_if=lambda value: value is None,
        description=description,
        json_schema_extra=_without_default,
    )


def _without_default(schema: dict[str, Any]) -> None:
    schema.pop("default", None)


class NextMoveOut(BaseModel):
    """One first move: why, and the call that makes it (none for a move Athena
    cannot make, such as stopping a process)."""

    why: str
    tool: str | None
    arguments: Open = Field(description="the call's arguments, by the tool's names")


class LastRunOut(BaseModel):
    run_id: str
    last_write_at: Timestamp


class NotebookLaneOut(BaseModel):
    """Your notebook page as the desk shows it: a bounded excerpt."""

    page_id: int
    space_id: int
    title: str
    updated_at: Timestamp
    excerpt: str
    excerpt_lines: int
    total_lines: int
    excerpt_truncated: bool
    meaning: str
    authored_by: AuthoredBy


class DeskBudgetOut(BudgetOut):
    """Your action budget, as every surface returns it; on the desk its window's
    start leaves stamped, like every timestamp a packet carries."""

    window_started_at: Timestamp
    # The desk's budget always carries the coordination counter, so no default
    # stands in for a key the builder dropped.
    coordination_limit: int | None
    coordination_used: int
    coordination_remaining: int | None


class IdentityOut(BaseModel):
    """Who you are, what your credential may do, and what you last ran."""

    id: int
    name: str | None
    email: str | None
    role: str | None
    is_agent: bool
    paused: bool
    scopes: list[str] | None = Field(
        description="your credential's scopes; null when it is not scope-limited "
        "(a session), which is not the same as an empty set"
    )
    budget: DeskBudgetOut | None
    approval_required: list[str]
    is_admin: bool
    seat_slug: str | None
    notebook: NotebookLaneOut | None
    last_run: LastRunOut | None


class ReviewRequestsLaneOut(BaseModel):
    items: list[Open]
    visible_total: int
    returned: int
    limit: int
    clipped: bool


class BoundedLaneOut(BaseModel):
    """A lane bounded by ``limit``, without a total of its own."""

    items: list[Open]
    limit: int
    clipped: bool
    meaning: str


class WorkerStopOut(BaseModel):
    """One of your workers the operator asked to stop, still unconfirmed."""

    worker_id: int
    worker_key: str
    kill_state: str
    kill_requested_at: Timestamp | None
    last_reported_at: Timestamp | None
    reporting_state: str


class WorkerStopsLaneOut(BaseModel):
    items: list[WorkerStopOut]
    total: int
    limit: int
    clipped: bool
    meaning: str


class QuestionsLaneOut(BaseModel):
    items: list[Open]
    total: int
    limit: int
    clipped: bool


class AccountRefOut(BaseModel):
    id: int
    name: str | None


class TargetRefOut(BaseModel):
    kind: str
    id: int


class PendingApprovalOut(BaseModel):
    id: int
    action_kind: str
    target: TargetRefOut
    requested_by: AccountRefOut
    requested_at: Timestamp


class ApprovalsLaneOut(BaseModel):
    items: list[PendingApprovalOut]
    total: int
    limit: int
    clipped: bool
    meaning: str


class AsksOut(BaseModel):
    """What someone asked of you and has not had answered."""

    review_requests: ReviewRequestsLaneOut = Field(
        description="current review requests for you, and superseded targets "
        "on review issues you still hold"
    )
    run_controls: BoundedLaneOut = Field(
        description="run controls addressed to you that nobody has answered"
    )
    worker_kill_requests: WorkerStopsLaneOut = Field(
        description="your workers the operator asked to stop, still unconfirmed"
    )
    claim_handoffs: BoundedLaneOut = Field(
        description="context handed to you on issues you hold, unacknowledged"
    )
    questions: QuestionsLaneOut = Field(
        description="open blocking questions another account asked on an issue "
        "you created, are assigned or delegated, and do not hold"
    )
    approvals: ApprovalsLaneOut = _absent_when_unset(
        "the approval queue's pending requests, oldest first: on an "
        "administrator's desk only"
    )


class ProtocolOut(BaseModel):
    """The work protocol: one claim at a time, nobody else's work, and a
    completion that does not close the issue."""

    claim_one_issue: bool
    do_not_touch_other_work: bool
    complete_does_not_close_issue: bool
    meaning: str


class DelegationsLaneOut(BaseModel):
    items: list[Open]
    limit: int
    has_more: bool = Field(
        description="the inbox pages by offset rather than counting a total"
    )
    next_offset: int | None


class ReadyLaneOut(BaseModel):
    """What you could claim now, in claim order: the desk's ``work.ready`` and
    the whole answer of ``GET /desk/ready``."""

    schema_: str = Field(alias="schema")
    observed_at: Timestamp
    items: list[Open]
    total: int
    limit: int
    clipped: bool
    held_by_you: int
    meaning: str


class CountedLaneOut(BaseModel):
    """A lane bounded by ``limit``, with the total it was cut from."""

    items: list[Open]
    total: int
    limit: int
    clipped: bool
    meaning: str


class NotOfferedLaneOut(CountedLaneOut):
    quiet_total: int = _absent_when_unset(
        "how many of `total` are held back because nothing has "
        "happened on them for `ATHENA_READY_QUIET_DAYS`; absent when none is",
    )


class WaitingOnOperatorLaneOut(BaseModel):
    items: list[Open]
    total: int
    limit: int
    clipped: bool
    not_offered: NotOfferedLaneOut = Field(
        description="issues the ready lane holds back from you until another "
        "account answers, or because they have gone quiet"
    )
    meaning: str


class WaitingOnLaneOut(BaseModel):
    items: list[Open]
    total: int
    limit: int
    clipped: bool
    older_than_hours: int
    meaning: str


class LeasesLaneOut(BaseModel):
    items: list[Open]
    total: int
    limit: int
    lapsed: list[Open]
    lapsed_total: int
    lapsed_clipped: bool
    lapsed_oldest_expires_at: Timestamp | None = Field(
        description="null when there is none, or when the list is clipped and "
        "it is unknown"
    )
    lapsed_oldest_expires_in_seconds: int | None
    meaning: str


class WorkOut(BaseModel):
    """What you hold, could take, asked for, and answer for."""

    protocol: ProtocolOut
    delegations: DelegationsLaneOut = Field(description="your delegation inbox")
    ready: ReadyLaneOut
    waiting_on_operator: WaitingOnOperatorLaneOut = Field(
        description="what you asked a human that is still open: your blocking "
        "questions and your approvals"
    )
    to_check: CountedLaneOut = Field(
        description="issues you answer for that another account completed and "
        "left open for you, with what their check reads"
    )
    checked: CountedLaneOut = Field(
        description="completions from the last 7 days on issues you answer for "
        "that have been answered since"
    )
    sub_issues_done: CountedLaneOut = Field(
        description="open issues of yours whose every sub-issue you can see is done"
    )
    blocked: CountedLaneOut = Field(
        description="open issues of yours that wait on a blocker that is not done"
    )
    waiting_on: WaitingOnLaneOut = Field(
        description="issues you delegated that nobody has claimed or worked on"
    )
    leases: LeasesLaneOut = Field(
        description="issues you hold now, and your rows the clock already released"
    )


class SignalsOut(BaseModel):
    """What changed while you were away."""

    unread_notifications: int
    notifications: list[Open]
    events_since_cursor: int | None = Field(
        description="null, not zero, when no cursor is set: never looked is not "
        "nothing new"
    )
    events_since_cursor_capped: bool
    latest_visible_event_id: int | None


class OfficeOut(BaseModel):
    """Your chair, the fence your claim declares, and what to sit in next: the
    desk's ``office`` and the whole answer of ``GET /office``."""

    schema_: str = Field(alias="schema")
    seat_slug: str | None
    seated: bool
    chair: Open | None
    next_to_sit: Open | None
    active_lease_count: int
    protocol: ProtocolOut
    fence: Open
    warnings: list[str]
    fence_overlaps: list[Open]
    semantics: Open


class CursorOut(BaseModel):
    user_id: int
    name: str
    after_id: int
    # The desk's `cursor` lane, as the advance answers it: one shape.
    updated_at: Timestamp


class DeskOut(BaseModel):
    """Your desk: the first moves, then every lane, at one snapshot."""

    schema_: str = Field(alias="schema")
    next: list[NextMoveOut] = Field(
        description="at most five first moves, in the fixed order docs/DESK.md "
        "states, ahead of every lane"
    )
    identity: IdentityOut
    asks: AsksOut
    work: WorkOut
    signals: SignalsOut
    office: OfficeOut
    cursor: CursorOut | None = Field(
        description="your stored position on the trail, or null before you set one"
    )


def render_fields() -> str:
    """docs/DESK.md's field reference: every field the full desk carries, its
    type, and what it holds, from :class:`DeskOut` itself."""
    rows = ["| Field | Type | What it holds |", "|---|---|---|"]
    _field_rows(DeskOut, "", rows)
    return "\n".join(rows) + "\n"


def _field_rows(model: type[BaseModel], prefix: str, rows: list[str]) -> None:
    for name, info in model.model_fields.items():
        path = f"{prefix}{info.alias or name}"
        kind, nested = _kind(info.annotation)
        if any(mark in info.metadata for mark in _TIMESTAMP_MARKS):
            kind = "timestamp"
        if info.exclude_if is not None:
            kind += ", absent when not set"
        doc = info.description or (_summary(nested) if nested is not None else "")
        doc = doc.replace("``", "`").replace("|", "\\|")
        rows.append(f"| `{path}` | {kind} | {doc} |")
        if nested is not None:
            items = "[]" if kind.startswith("list") else ""
            _field_rows(nested, f"{path}{items}.", rows)


def _kind(annotation: Any) -> tuple[str, type[BaseModel] | None]:
    """How a field's type reads in the reference, and the model inside it."""
    args = [arg for arg in get_args(annotation) if arg is not type(None)]
    if get_origin(annotation) in (UnionType, Union) and len(args) == 1:
        kind, nested = _kind(args[0])
        return f"{kind} or null", nested
    if get_origin(annotation) is list:
        kind, nested = _kind(get_args(annotation)[0])
        return f"list of {kind}s", nested
    if annotation == Open:
        return "object", None
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return "object", annotation
    if annotation == Timestamp:
        return "timestamp", None
    return _SCALARS.get(annotation, str(annotation)), None


_SCALARS: dict[Any, str] = {int: "integer", str: "string", bool: "boolean"}
#: What marks a field typed ``Timestamp``: pydantic keeps them as its metadata.
_TIMESTAMP_MARKS = get_args(Timestamp)[1:]


def _summary(model: type[BaseModel]) -> str:
    """A model's docstring as one line, for the row of the field that holds it."""
    return " ".join((model.__doc__ or "").split())
