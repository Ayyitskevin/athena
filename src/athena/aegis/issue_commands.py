"""Application commands for audited Aegis issue writes.

HTTP is only a transport concern. The REST and browser adapters both call this
module so authorization, normalization, validation, persistence, projections,
and audit emission have one owner. Each command holds one SQLite transaction:
the issue row, cross-links, search index, activity event, watches, and mentions
either all become durable or all roll back.

The migration is intentionally vertical. Create, the editable core fields
(title/body/status/priority), assignee and project now live here; the
remaining issue mutations can move command-by-command without a flag day.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Literal

from athena.aegis import (
    contributors as contributors_data,
    dependencies,
    issue_activity,
    issue_etags,
    issues,
    leases,
    projects,
    statuses,
)
from athena.core import (
    access,
    activity,
    approvals,
    budgets,
    db,
    etag,
    identity,
    labels,
    packet_time,
    tokens,
    users,
)

ErrorKind = Literal[
    "unauthorized",
    "forbidden",
    "not_found",
    "invalid",
    "conflict",
    "precondition_required",
    "invalid_precondition",
    "precondition_too_large",
    "precondition_failed",
    "lease_generation_required",
    "invalid_lease_generation",
    "lease_generation_mismatch",
]


class IssueCommandError(Exception):
    """A transport-neutral command rejection.

    Adapters translate ``kind`` into their own status vocabulary (REST uses 422
    for invalid input while an HTML form uses 400) without reimplementing the
    business rule that produced ``detail``. ``extra`` holds structured fields a
    machine reader needs beside the prose (the problems of a completion report,
    the status names a project offers); a JSON adapter writes them beside
    ``detail``.
    """

    def __init__(
        self,
        kind: ErrorKind,
        detail: str,
        *,
        current_etag: str | None = None,
        code: str | None = None,
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail
        self.current_etag = current_etag
        self.code = code
        self.extra = extra


class _UnsetType:
    __slots__ = ()


UNSET = _UnsetType()

# The account the automation engine acted as, before that engine was cut. Its
# past acts are in the trail, and the ready queue does not count one as an answer.
AUTOMATION_ACTOR_EMAIL = "automation@athena.system"
# Another account holds the issue's active lease. The lease commands raise it too.
CLAIM_HELD_CODE = "claim_held"
BLOCKED_CLOSE_POLICY_ERROR_CODE = "blocked_issue_close_policy"
BLOCKED_CLOSE_POLICY_ERROR_DETAIL = "blocked issue close policy denied this update"


#: The refusal a bearer-token caller meets when it sends an issue's title or body
#: without If-Match (F10, D20). The browser's forms and the trusted actor header
#: carry no token and are not asked; other fields keep If-Match optional.
TEXT_PRECONDITION_REQUIRED_DETAIL = (
    "If-Match is required to change an issue's title or body with a bearer token: "
    "read the issue and send its current ETag"
)


def _is_bearer_caller(actor: dict) -> bool:
    """Whether the actor arrived on a bearer token (``tokens.resolve_token`` stamps
    ``_token_id``). A browser session and the trusted actor header carry none."""
    return actor.get("_token_id") is not None


#: The structured field a refused status carries: the names the project offers.
VALID_STATUSES_FIELD = "valid_statuses"

#: The one answer delegation gives for an account it will not take: one that does
#: not exist, one that was removed and one that is not an agent read alike, so
#: delegation cannot tell a member which ids exist (D19).
NO_DELEGATION_TARGET_DETAIL = "no agent account with that id"
#: The answer assignment and a plain contributor add give for an account they
#: will not take: one that does not exist and one that was removed read alike.
NO_ASSIGNMENT_TARGET_DETAIL = "no such user"


def account_is_eligible(target: dict | None, *, delegation: bool) -> bool:
    """The rule every write that takes an account id applies to it: assignment,
    delegation, a contributor add, and the same parts of a composed create.

    An account that does not exist, or that was removed, is refused: removal
    hides an account from every list, picker and lookup, so a write must not
    find it either (F9). Assignment then takes any account; delegation takes an
    agent. Paused accounts are taken, as they always were. The commands also
    refuse an account that cannot see the issue's project
    (:func:`_eligible_target`).
    :func:`eligible_accounts` lists only accounts this rule takes.
    """
    if target is None or target.get("removed_at"):
        return False
    return bool(target["is_agent"]) if delegation else True


def _eligible_target(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    delegation: bool,
    project_id: int | None,
) -> dict:
    """The target account, or the command's one refusal for it.

    An account that cannot see the issue's project is refused with the same
    answer as one that does not exist (decided 2026-11-26): work handed to
    someone who cannot read it is never useful, and naming them in the answer
    would disclose an account :func:`eligible_accounts` deliberately omits.
    """
    target = users.get_user(conn, user_id)
    if not account_is_eligible(
        target, delegation=delegation
    ) or not access.can_see_project_or_backlog(conn, target, project_id):
        raise IssueCommandError(
            "invalid",
            NO_DELEGATION_TARGET_DETAIL if delegation else NO_ASSIGNMENT_TARGET_DETAIL,
        )
    assert target is not None
    return target


#: How many eligible accounts one page of :func:`eligible_accounts` holds.
ELIGIBLE_ACCOUNTS_DEFAULT_LIMIT = 50
ELIGIBLE_ACCOUNTS_MAX_LIMIT = 100


def eligible_accounts(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    limit: int = ELIGIBLE_ACCOUNTS_DEFAULT_LIMIT,
    after_id: int = 0,
) -> tuple[list[dict], bool]:
    """One page of the accounts that can see one issue and that the assignment
    command takes (D19): ``{id, name, is_agent}`` each, ordered by id, starting
    after ``after_id``, and whether more follow. Who can see and
    work the issue, for a caller who can see it and holds a write role; whether
    the caller may itself assign or delegate this issue is the write's own
    check. A read, not a write: it changes nothing.

    The issue must be visible to the caller (a hidden one is ``not_found``,
    exactly like a missing one); then the caller must hold a write role. A row
    is an account :func:`account_is_eligible` takes for assignment (so never a
    removed one) and that can see the issue's project. Every listed account is
    therefore accepted by assignment, and every listed agent by delegation, and
    the commands refuse every account this list omits. Paused accounts are
    listed, with no pause state.
    """
    if actor is None:
        raise IssueCommandError("unauthorized", "authentication required")
    issue = _visible_issue(conn, actor, issue_id)
    if not identity.can_write(actor):
        raise IssueCommandError("forbidden", "viewer role is read-only")
    rows = [
        {"id": user["id"], "name": user["name"], "is_agent": bool(user["is_agent"])}
        for user in users.list_users(conn)
        if account_is_eligible(user, delegation=False)
        and int(user["id"]) > after_id
        and access.can_see_project_or_backlog(conn, user, issue["project_id"])
    ]
    rows.sort(key=lambda row: row["id"])
    return rows[:limit], len(rows) > limit


def _unknown_status(
    conn: sqlite3.Connection, project_id: int | None
) -> IssueCommandError:
    """The refusal for a status the issue's (final) project does not offer. It
    lists the names that project does offer, so the caller can correct the call
    without another read. Raised only after the project's visibility is settled,
    so it never names the statuses of a project the caller cannot see."""
    return IssueCommandError(
        "invalid",
        "no such status for this project",
        extra={VALID_STATUSES_FIELD: statuses.status_names(conn, project_id)},
    )


def unknown_status(
    conn: sqlite3.Connection, project_id: int | None
) -> IssueCommandError:
    """:func:`_unknown_status` for a caller that checks a status before an act
    that precedes the status change (``claim_close_commands``)."""
    return _unknown_status(conn, project_id)


def visible_issue_or_none(
    conn: sqlite3.Connection, actor: dict, issue_id: int
) -> dict | None:
    """The issue if ``actor`` may see it, else None (hidden reads as missing)."""
    try:
        return _visible_issue(conn, actor, issue_id)
    except IssueCommandError:
        return None


def _require_issue_writer(actor: dict | None) -> dict:
    if actor is None:
        raise IssueCommandError("unauthorized", "authentication required")
    if not identity.can_write(actor):
        raise IssueCommandError("forbidden", "viewer role is read-only")
    if not identity.token_has_scope(actor, tokens.ISSUE_WRITE_SCOPE):
        raise IssueCommandError(
            "forbidden", f"token scope required: {tokens.ISSUE_WRITE_SCOPE}"
        )
    return actor


def _visible_issue(conn: sqlite3.Connection, actor: dict, issue_id: int) -> dict:
    issue = issues.get_issue(conn, issue_id)
    if issue is None or not access.can_see_project_or_backlog(
        conn, actor, issue["project_id"]
    ):
        raise IssueCommandError("not_found", "no such issue")
    return issue


def _modifiable_issue(conn: sqlite3.Connection, issue: dict, actor: dict) -> dict:
    if not issues.can_act_on(conn, issue, actor):
        raise IssueCommandError(
            "forbidden",
            "only the issue creator, assignee, a delegated contributor, "
            "or an admin may modify it",
        )
    return issue


def _writable_issue(conn: sqlite3.Connection, actor: dict, issue_id: int) -> dict:
    return _modifiable_issue(conn, _visible_issue(conn, actor, issue_id), actor)


def _check_issue_precondition(
    conn: sqlite3.Connection,
    issue: dict,
    if_match: list[str] | None,
    *,
    required_detail: str | None = None,
    exact: bool = False,
) -> None:
    """Evaluate one issue precondition against the current public representation.

    The caller must hold the write transaction that owns the mutation. Optional
    issue updates retain normal HTTP If-Match list/wildcard semantics; commands
    using exact mode require one actual strong tag so callers cannot bypass a
    reviewed-revision gate with a wildcard or a list.
    """
    if if_match is None:
        if required_detail is not None:
            raise IssueCommandError(
                "precondition_required",
                required_detail,
            )
        return

    current_etag = issue_etags.current_etag(conn, issue)
    try:
        condition = etag.parse_if_match(if_match)
        matches = (
            condition.single_strong_tag() == current_etag
            if exact
            else condition.matches(current_etag)
        )
    except etag.IfMatchTooLarge as exc:
        raise IssueCommandError(
            "precondition_too_large",
            str(exc),
        ) from exc
    except etag.InvalidIfMatch as exc:
        raise IssueCommandError(
            "invalid_precondition",
            str(exc),
        ) from exc
    if not matches:
        raise IssueCommandError(
            "precondition_failed",
            "If-Match precondition failed",
            current_etag=current_etag,
        )


def get_writable_issue(
    conn: sqlite3.Connection, *, actor: dict | None, issue_id: int
) -> dict:
    """Return the issue this actor may modify, using the command policy owner.

    Browser forms use this before rendering edit/close-confirmation UI. Mutating
    commands repeat the check under their write transaction so this convenience
    read is never treated as authorization for a later write.
    """
    if actor is None:
        raise IssueCommandError("unauthorized", "authentication required")
    # Preserve the browser's visibility-first contract: a hidden or missing
    # issue returns the same 404 for every signed-in actor. Only a visible issue
    # proceeds to the role/scope and creator-or-assignee checks.
    issue = _visible_issue(conn, actor, issue_id)
    _require_issue_writer(actor)
    return _modifiable_issue(conn, issue, actor)


#: The most delegations or blockers one create applies (C9). One create holds
#: the writer reservation for all of them; more is a loop of separate writes.
MAX_CREATE_DELEGATES = 20
MAX_CREATE_BLOCKERS = 20


def _id_value(name: str, value: object) -> int | None:
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise IssueCommandError("invalid", f"{name} must be an integer")
    return value


def _id_list(name: str, values: object, maximum: int) -> list[int]:
    if not isinstance(values, list | tuple):
        raise IssueCommandError("invalid", f"{name} must be a list of integers")
    if len(values) > maximum:
        raise IssueCommandError("invalid", f"{name} takes at most {maximum} ids")
    if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
        raise IssueCommandError("invalid", f"{name} must be a list of integers")
    return list(values)


def create_issue(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    title: str,
    body: str = "",
    status: str | None = None,
    priority: str = "medium",
    project_id: int | None = None,
    parent_id: int | None = None,
    assignee_id: int | None = None,
    delegate_ids: list[int] | tuple[int, ...] = (),
    blocked_by: list[int] | tuple[int, ...] = (),
) -> dict:
    """Create one issue and its first audit/projection state atomically.

    ``parent_id``, ``assignee_id``, ``delegate_ids`` and ``blocked_by`` set the
    issue up in the same transaction (C9), each through the command that owns
    that write when it is made on its own: :func:`set_issue_parent`, the
    assignee path of :func:`update_issue`, :func:`add_contributor` with
    ``require_agent`` (the delegate route's) and :func:`link_issues` with
    ``blocked_by``. Each is checked exactly as that command checks it and
    records the events it records; a hidden parent or blocker reads as a
    missing one, as there. The commands compose inside this transaction
    (``db.transaction`` nests as a savepoint), so a refusal of any part rolls
    back the issue and every part before it: nothing is created.

    Metered: an actor with a durable budget spends one action here (see
    ``core.budgets``), however many parts the create carries; the composed
    assignment does not charge again. Unbudgeted actors — the default — are
    unaffected."""
    actor = _require_issue_writer(actor)
    parent_id = _id_value("parent_id", parent_id)
    assignee_id = _id_value("assignee_id", assignee_id)
    delegates = _id_list("delegate_ids", delegate_ids, MAX_CREATE_DELEGATES)
    blockers = _id_list("blocked_by", blocked_by, MAX_CREATE_BLOCKERS)
    if not isinstance(title, str):
        raise IssueCommandError("invalid", "title must be a string")
    if not isinstance(body, str):
        raise IssueCommandError("invalid", "body must be a string")
    if status is not None and not isinstance(status, str):
        raise IssueCommandError("invalid", "status must be a string")
    if not isinstance(priority, str):
        raise IssueCommandError("invalid", "priority must be a string")
    if project_id is not None and (
        not isinstance(project_id, int) or isinstance(project_id, bool)
    ):
        raise IssueCommandError("invalid", "project_id must be an integer")
    title = title.strip()
    if not title:
        raise IssueCommandError("invalid", "title cannot be empty")
    if priority not in issues.PRIORITIES:
        raise IssueCommandError("invalid", "unknown priority")

    with db.transaction(conn, immediate=True):
        # Charge inside the write lock so the charge and the row commit together.
        budgets.charge(conn, actor)
        # Unknown and invisible projects deliberately collapse into one error so
        # a write cannot probe a private container's existence.
        if project_id is not None and not access.can_see_project(
            conn, actor, project_id
        ):
            raise IssueCommandError("invalid", "no such project")
        if status is None:
            status = statuses.first_status(conn, project_id)
        elif not statuses.is_valid(conn, project_id, status):
            raise _unknown_status(conn, project_id)
        issue = issues.create_issue(
            conn,
            title=title,
            body=body,
            status=status,
            priority=priority,
            project_id=project_id,
            created_by=actor["id"],
            commit=False,
        )
        issue_activity.record_created(
            conn,
            actor_id=actor["id"],
            issue_id=issue["id"],
            body=issue["body"],
            commit=False,
        )
        issue_id = issue["id"]
        if parent_id is not None:
            issue = set_issue_parent(
                conn, actor=actor, issue_id=issue_id, parent_id=parent_id
            )
        if assignee_id is not None:
            issue = _update_issue(
                conn,
                actor=actor,
                issue_id=issue_id,
                title=UNSET,
                body=UNSET,
                status=UNSET,
                priority=UNSET,
                assignee_id=assignee_id,
                project_id=UNSET,
                if_match=None,
                override_blocked_close=False,
                meter=False,
            )
        for user_id in delegates:
            add_contributor(
                conn,
                actor=actor,
                issue_id=issue_id,
                user_id=user_id,
                require_agent=True,
            )
        for blocker_id in blockers:
            link_issues(
                conn,
                actor=actor,
                issue_id=issue_id,
                target_ref=str(blocker_id),
                relation="blocked_by",
            )
    return issue


def update_issue(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    title: str | None | _UnsetType = UNSET,
    body: str | None | _UnsetType = UNSET,
    status: str | None | _UnsetType = UNSET,
    priority: str | None | _UnsetType = UNSET,
    assignee_id: int | None | _UnsetType = UNSET,
    project_id: int | None | _UnsetType = UNSET,
    if_match: list[str] | None = None,
    override_blocked_close: bool = False,
) -> dict:
    """Update editable issue fields and all resulting audit facts atomically.

    Metered: an actor with a durable budget spends one action here (see
    ``core.budgets``). Unbudgeted actors — the default — are unaffected."""
    actor = _require_issue_writer(actor)
    return _update_issue(
        conn,
        actor=actor,
        issue_id=issue_id,
        title=title,
        body=body,
        status=status,
        priority=priority,
        assignee_id=assignee_id,
        project_id=project_id,
        if_match=if_match,
        override_blocked_close=override_blocked_close,
    )


def restore_issue_text(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    title: str | _UnsetType = UNSET,
    body: str | _UnsetType = UNSET,
    expect_title_sha256: str | None = None,
    expect_body_sha256: str | None = None,
) -> dict:
    """Put back the title and/or body an ``issue_edited`` event replaced: the
    write undo makes (``aegis/issue_undo``), as ``actor``, through the same
    command as every edit, so role, scope, visibility and budget apply.

    Its precondition is the text itself rather than an ETag: each field it
    restores must still hash to ``expect_*_sha256``, the digest of the text the
    undone edit left, checked under the write lock. That is exact where it
    matters (the text a later edit replaced is never overwritten) and lets a
    later change to any other field stand, so a bearer-token caller undoing an
    edit sends no If-Match. A mismatch refuses as ``precondition_failed``."""
    actor = _require_issue_writer(actor)
    expected: dict[str, str] = {}
    if title is not UNSET:
        if expect_title_sha256 is None:
            raise IssueCommandError("invalid", "a restored title needs its digest")
        expected["title"] = expect_title_sha256
    if body is not UNSET:
        if expect_body_sha256 is None:
            raise IssueCommandError("invalid", "a restored body needs its digest")
        expected["body"] = expect_body_sha256
    if not expected:
        raise IssueCommandError("invalid", "no fields to update")
    return _update_issue(
        conn,
        actor=actor,
        issue_id=issue_id,
        title=title,
        body=body,
        status=UNSET,
        priority=UNSET,
        assignee_id=UNSET,
        project_id=UNSET,
        if_match=None,
        override_blocked_close=False,
        text_precondition=expected,
    )


def _string_value(name: str, value: str | None | _UnsetType) -> str | None:
    if value is UNSET or value is None:
        return None
    if not isinstance(value, str):
        raise IssueCommandError("invalid", f"{name} must be a string")
    return value


def _nullable_int_value(name: str, value: int | None | _UnsetType) -> int | None:
    if value is UNSET:
        return None
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise IssueCommandError("invalid", f"{name} must be an integer or null")
    return value


def _blocked_close_policy_enabled(
    conn: sqlite3.Connection, project_id: int | None
) -> bool:
    if project_id is None:
        return False
    project = projects.get_project(conn, project_id)
    return bool(project and project.get("block_agent_closes_when_blocked", False))


def claim_held(
    conn: sqlite3.Connection, actor: dict, existing: dict, detail: str
) -> IssueCommandError:
    """``claim_held``, with the holder and the expiry its detail names as fields
    (F11). They name another account's lease, so they are filled only when the
    caller could read that lease over REST (``GET /issues/{id}/lease``), the
    fence refusal's rule; otherwise both are null and the body is otherwise the
    same. Every caller today has settled that the actor sees the issue first.

    ``events_after`` is the cursor the registered ``next`` waits from:
    ``wait_for_events(kind="issue", target=<issue>, after=events_after)`` parks
    until the holder's next event on the issue, never on its history."""
    issue_id = int(existing["issue_id"])
    visible = access.can_see_issue(conn, actor, issue_id)
    return IssueCommandError(
        "conflict",
        detail,
        code=CLAIM_HELD_CODE,
        extra={
            "holder": (
                {"id": int(existing["holder_id"]), "name": existing["holder_name"]}
                if visible
                else None
            ),
            "expires_at": existing["expires_at"] if visible else None,
            "events_after": (
                newest_issue_event_id(conn, actor, issue_id) if visible else None
            ),
        },
    )


def newest_issue_event_id(conn: sqlite3.Connection, actor: dict, issue_id: int) -> int:
    """The newest event on the issue this actor may read, or 0: the cursor a
    refusal hands out so that a wait on the issue answers only with what comes
    next. Read through the gated feed, so it never names a hidden event."""
    newest = activity.list_activity(
        conn, target_kind="issue", target_id=issue_id, limit=1, actor=actor
    )
    return int(newest[0]["id"]) if newest else 0


def reject_agent_end_of_held(
    conn: sqlite3.Connection,
    actor: dict,
    issue_id: int,
    verb: Literal["close", "archive"],
) -> None:
    """Refuse an agent's close or archive of an issue another account is working.

    A lease says one account is on the issue. Two agents delegated the same
    issue may both write it, and a close by the one that does not hold it ended
    the other's work without telling either; an archive hides it from every
    list. Only those two are refused: a comment, a priority or a non-final
    status still lands. The holder may do either, an expired lease holds
    nothing, and a person is never refused here (the caller asks only for an
    agent).
    """
    lease = leases.get_lease(conn, issue_id)
    if lease is None or not lease["active"] or lease["holder_id"] == actor["id"]:
        return
    raise claim_held(
        conn,
        actor,
        lease,
        f"issue is claimed by {lease['holder_name']} until "
        f"{packet_time.rfc3339(lease['expires_at'])}: an agent may not {verb} it "
        f"under them. Comment what you found; its holder or a person may {verb} it",
    )


def _reject_blocked_close_policy() -> None:
    raise IssueCommandError(
        "conflict",
        BLOCKED_CLOSE_POLICY_ERROR_DETAIL,
        code=BLOCKED_CLOSE_POLICY_ERROR_CODE,
    )


def _record_issue_update_activity(
    conn: sqlite3.Connection,
    *,
    actor_id: int,
    issue_id: int,
    before: dict,
    updated: dict,
    provided: set[str],
    project_changed: bool,
    cleared_sprint_id: int | None,
    policy_override_used: bool,
) -> None:
    """Record the activity events for one issue edit, inside the caller's transaction.

    It runs after every decision is made and every write has landed: it only
    describes what happened.

    Every call passes commit=False: the caller owns the transaction, and the
    events must land or roll back with the mutation that caused them.
    """
    transition_project_ids = (
        {before["project_id"], updated["project_id"]} if project_changed else None
    )
    if "status" in provided or project_changed:
        issue_activity.record_status_change(
            conn,
            actor_id=actor_id,
            issue_id=issue_id,
            before=before["status"],
            after=updated["status"],
            commit=False,
            issue_project_ids=transition_project_ids,
            before_project_id=before["project_id"],
            after_project_id=updated["project_id"],
        )
    if "priority" in provided:
        issue_activity.record_priority_change(
            conn,
            actor_id=actor_id,
            issue_id=issue_id,
            before=before["priority"],
            after=updated["priority"],
            commit=False,
        )
    if "assignee_id" in provided:
        issue_activity.record_assignee_change(
            conn,
            actor_id=actor_id,
            issue_id=issue_id,
            before=before["assignee_id"],
            after=updated["assignee_id"],
            commit=False,
        )
    if "project_id" in provided:
        issue_activity.record_project_change(
            conn,
            actor_id=actor_id,
            issue_id=issue_id,
            before=before["project_id"],
            after=updated["project_id"],
            commit=False,
        )
    # A move to another project takes the issue out of its sprint, which was the
    # old project's (issues.set_project): the trail says so, as it always did.
    if cleared_sprint_id is not None:
        issue_activity.record_sprint_cleared(
            conn,
            actor_id=actor_id,
            issue_id=issue_id,
            sprint_id=cleared_sprint_id,
            commit=False,
            issue_project_ids=transition_project_ids,
        )
    if policy_override_used:
        issue_activity.record_blocked_close_override(
            conn,
            actor_id=actor_id,
            issue_id=issue_id,
            issue_project_ids=transition_project_ids,
            commit=False,
        )
    issue_activity.record_edited(
        conn,
        actor_id=actor_id,
        issue_id=issue_id,
        before=before,
        after=updated,
        commit=False,
    )


@dataclass(frozen=True, slots=True)
class _IssueEdit:
    """One edit's values, each validated before anything is written."""

    provided: frozenset[str]
    project_value: int | None
    final_project_id: int | None
    project_changed: bool
    cleared_sprint_id: int | None
    assignee_value: int | None
    title: str | None
    body: str | None
    status: str | None
    priority: str | None
    text_sent: bool


def _update_issue(
    conn: sqlite3.Connection,
    *,
    actor: dict,
    issue_id: int,
    title: str | None | _UnsetType,
    body: str | None | _UnsetType,
    status: str | None | _UnsetType,
    priority: str | None | _UnsetType,
    assignee_id: int | None | _UnsetType,
    project_id: int | None | _UnsetType,
    if_match: list[str] | None,
    override_blocked_close: bool,
    meter: bool = True,
    text_precondition: dict[str, str] | None = None,
) -> dict:
    """Edit an issue's core fields, assignee and project in one transaction.

    The steps run in an order that must hold: who may write which issue is
    settled before anything says whether the submitted fields are valid; every
    field is checked before the precondition's result is disclosed; the
    blocked-close policy and another account's claim refuse before an approval
    is asked for; and nothing is written until all of that has passed.
    """
    with db.transaction(conn, immediate=True):
        # Charge the actor's durable budget inside the write lock, so the charge and
        # the mutation commit or roll back together and two concurrent writes cannot
        # both spend the last unit. Unbudgeted actors (the default) are unaffected.
        if meter:
            budgets.charge(conn, actor)
        actor, before, actor_is_agent = _writer_and_issue(conn, actor, issue_id)
        edit = _validated_edit(
            conn,
            actor,
            before,
            issue_id,
            title=title,
            body=body,
            status=status,
            priority=priority,
            assignee_id=assignee_id,
            project_id=project_id,
            override_blocked_close=override_blocked_close,
        )
        _check_edit_precondition(
            conn,
            actor,
            before,
            if_match=if_match,
            text_precondition=text_precondition,
            text_sent=edit.text_sent,
        )
        closing, policy_override_used = _blocked_close_decision(
            conn,
            before,
            issue_id,
            edit,
            actor_is_agent=actor_is_agent,
            override_blocked_close=override_blocked_close,
        )
        if closing and actor_is_agent:
            reject_agent_end_of_held(conn, actor, issue_id, "close")
        # The human-in-the-loop gate, checked AFTER the two hard refusals above:
        # there is no point asking approval for a close that would be refused
        # anyway, and an approval is not spent on one. Gating is
        # opt-in per actor; an approved request is spent here, inside the same
        # transaction as the close it authorizes.
        if closing:
            approvals.require(
                conn,
                actor,
                action_kind=approvals.ACTION_ISSUE_CLOSE,
                target_kind="issue",
                target_id=issue_id,
            )
        updated = _write_issue_edit(conn, issue_id, edit)
        _record_issue_update_activity(
            conn,
            actor_id=actor["id"],
            issue_id=issue_id,
            before=before,
            updated=updated,
            provided=set(edit.provided),
            project_changed=edit.project_changed,
            cleared_sprint_id=edit.cleared_sprint_id,
            policy_override_used=policy_override_used,
        )
        if closing:
            _note_held_lease(conn, actor["id"], issue_id, updated)
    return updated


def _writer_and_issue(
    conn: sqlite3.Connection, actor: dict, issue_id: int
) -> tuple[dict, dict, bool]:
    """The live actor, the issue it may write, and whether it acts as an agent.

    Read under the write lock. The actor counts as an agent if either the
    snapshot it arrived with or its live row says so.
    """
    snapshot_is_agent = bool(actor.get("is_agent"))
    live_actor = users.get_user(conn, actor["id"])
    if live_actor is None:
        raise IssueCommandError("forbidden", "actor is no longer available")
    actor = {**actor, **live_actor}
    if actor.get("removed_at"):
        raise IssueCommandError("forbidden", "account is removed")
    if actor.get("paused_at"):
        raise IssueCommandError("forbidden", "account is paused")
    actor = _require_issue_writer(actor)
    before = _writable_issue(conn, actor, issue_id)
    if before is None:
        raise IssueCommandError("not_found", "no such issue")
    return actor, before, snapshot_is_agent or bool(actor.get("is_agent"))


def _validated_edit(
    conn: sqlite3.Connection,
    actor: dict,
    before: dict,
    issue_id: int,
    *,
    title: str | None | _UnsetType,
    body: str | None | _UnsetType,
    status: str | None | _UnsetType,
    priority: str | None | _UnsetType,
    assignee_id: int | None | _UnsetType,
    project_id: int | None | _UnsetType,
    override_blocked_close: bool,
) -> _IssueEdit:
    """Check every submitted value, in the order a refusal names them."""
    provided = frozenset(
        name
        for name, value in (
            ("title", title),
            ("body", body),
            ("status", status),
            ("priority", priority),
            ("assignee_id", assignee_id),
            ("project_id", project_id),
        )
        if value is not UNSET
    )
    if not provided:
        raise IssueCommandError("invalid", "no fields to update")
    if not isinstance(override_blocked_close, bool):
        raise IssueCommandError("invalid", "override_blocked_close must be a boolean")
    project_value, final_project_id, assignee_value = _validated_destination(
        conn, actor, before, project_id=project_id, assignee_id=assignee_id
    )
    project_changed = final_project_id != before["project_id"]
    title_value, body_value, status_value, priority_value = _validated_text(
        conn, final_project_id, title=title, body=body, status=status, priority=priority
    )
    return _IssueEdit(
        provided=provided,
        project_value=project_value,
        final_project_id=final_project_id,
        project_changed=project_changed,
        # The move takes the issue out of a sprint it is still in (set_project).
        cleared_sprint_id=(
            issues.sprint_of(conn, issue_id) if project_changed else None
        ),
        assignee_value=assignee_value,
        title=title_value,
        body=body_value,
        status=status_value,
        priority=priority_value,
        text_sent=any(
            value is not UNSET and value is not None for value in (title, body)
        ),
    )


def _validated_destination(
    conn: sqlite3.Connection,
    actor: dict,
    before: dict,
    *,
    project_id: int | None | _UnsetType,
    assignee_id: int | None | _UnsetType,
) -> tuple[int | None, int | None, int | None]:
    """The project sent, the project the issue ends in, and the assignee sent.

    A project the actor cannot see reads as missing, and the assignee must be
    able to take work in the project the issue ends in.
    """
    project_value = _nullable_int_value("project_id", project_id)
    final_project_id = (
        project_value if project_id is not UNSET else before["project_id"]
    )
    if (
        project_id is not UNSET
        and project_value is not None
        and not access.can_see_project(conn, actor, project_value)
    ):
        raise IssueCommandError("invalid", "no such project")
    assignee_value = _nullable_int_value("assignee_id", assignee_id)
    if assignee_id is not UNSET and assignee_value is not None:
        _eligible_target(
            conn,
            assignee_value,
            delegation=False,
            project_id=final_project_id,
        )
    return project_value, final_project_id, assignee_value


def _validated_text(
    conn: sqlite3.Connection,
    final_project_id: int | None,
    *,
    title: str | None | _UnsetType,
    body: str | None | _UnsetType,
    status: str | None | _UnsetType,
    priority: str | None | _UnsetType,
) -> tuple[str | None, str | None, str | None, str | None]:
    """The title (stripped), body, status and priority sent, each checked.

    A status must be one the project the issue ends in has.
    """
    title_value = _string_value("title", title)
    normalized_title = title_value.strip() if title_value is not None else None
    if title_value is not None and not normalized_title:
        raise IssueCommandError("invalid", "title cannot be empty")
    body_value = _string_value("body", body)
    status_value = _string_value("status", status)
    priority_value = _string_value("priority", priority)
    if priority_value is not None and priority_value not in issues.PRIORITIES:
        raise IssueCommandError("invalid", "unknown priority")
    if status_value is not None and not statuses.is_valid(
        conn, final_project_id, status_value
    ):
        raise _unknown_status(conn, final_project_id)
    return normalized_title, body_value, status_value, priority_value


def _check_edit_precondition(
    conn: sqlite3.Connection,
    actor: dict,
    before: dict,
    *,
    if_match: list[str] | None,
    text_precondition: dict[str, str] | None,
    text_sent: bool,
) -> None:
    """Refuse an edit made against a revision the issue no longer has.

    It runs after authorization and every field check, so a refusal here
    discloses nothing those did not. The current representation and the
    comparison are both inside the caller's BEGIN IMMEDIATE transaction, so two
    writers holding the same tag cannot both pass and write.
    """
    if text_precondition is not None:
        # Undo's restore: the text this edit replaced must still be the text
        # the undone edit left (restore_issue_text).
        for name, digest in text_precondition.items():
            if issue_activity.text_digest(before[name]) != digest:
                raise IssueCommandError(
                    "precondition_failed",
                    f"the issue's {name} has changed since that edit",
                    current_etag=issue_etags.current_etag(conn, before),
                )
        return
    # A bearer-token caller that sends a title or body must say which
    # revision it read: exactly one strong tag, as a claim takes, so `*` or a
    # list cannot stand in for a read. A browser form and the trusted actor
    # header carry no token; every other field keeps If-Match optional, with
    # its list and wildcard forms.
    text_guarded = text_sent and _is_bearer_caller(actor)
    _check_issue_precondition(
        conn,
        before,
        if_match,
        required_detail=(TEXT_PRECONDITION_REQUIRED_DETAIL if text_guarded else None),
        exact=text_guarded,
    )


def _blocked_close_decision(
    conn: sqlite3.Connection,
    before: dict,
    issue_id: int,
    edit: _IssueEdit,
    *,
    actor_is_agent: bool,
    override_blocked_close: bool,
) -> tuple[bool, bool]:
    """Whether the edit closes the issue, and whether it overrides the policy to.

    A project with the blocked-close policy refuses to close an issue with an
    open blocker, and refuses an agent that would move such an issue out to a
    project without the policy. A person may override the first by asking; an
    agent may not override either.
    """
    final_status = edit.status or before["status"]
    if (
        edit.project_changed
        and edit.status is None
        and not statuses.is_valid(conn, edit.final_project_id, final_status)
    ):
        final_status = statuses.first_status(conn, edit.final_project_id)
    closing = not statuses.is_done(
        conn, before["project_id"], before["status"]
    ) and statuses.is_done(conn, edit.final_project_id, final_status)
    source_policy_enabled = _blocked_close_policy_enabled(conn, before["project_id"])
    final_policy_enabled = _blocked_close_policy_enabled(conn, edit.final_project_id)
    protected_close = closing and (source_policy_enabled or final_policy_enabled)
    agent_policy_escape = (
        actor_is_agent
        and edit.project_changed
        and source_policy_enabled
        and not final_policy_enabled
    )
    if (protected_close or agent_policy_escape) and dependencies.open_blockers(
        conn, issue_id
    ):
        if actor_is_agent or not override_blocked_close:
            _reject_blocked_close_policy()
        return closing, closing
    return closing, False


def _write_issue_edit(
    conn: sqlite3.Connection, issue_id: int, edit: _IssueEdit
) -> dict:
    """Write a validated edit inside the caller's transaction."""
    if "project_id" in edit.provided:
        moved = issues.set_project(conn, issue_id, edit.project_value, commit=False)
        if moved is None:
            raise IssueCommandError("not_found", "no such issue")
    updated = issues.update_issue(
        conn,
        issue_id,
        title=edit.title,
        body=edit.body,
        status=edit.status,
        priority=edit.priority,
        commit=False,
    )
    # The row was read after the write lock was acquired, so disappearing
    # here would indicate corruption or an unexpected trigger, not a normal
    # request race.
    if updated is None:
        raise IssueCommandError("not_found", "no such issue")
    if "assignee_id" in edit.provided:
        updated = issues.set_assignee(
            conn,
            issue_id,
            edit.assignee_value,
            commit=False,
        )
        if updated is None:
            raise IssueCommandError("not_found", "no such issue")
    return updated


def _note_held_lease(
    conn: sqlite3.Connection, actor_id: int, issue_id: int, updated: dict
) -> None:
    """Tell a closer who holds the issue's lease that closing did not release it."""
    lease = leases.get_lease(conn, issue_id)
    if lease is None or lease["holder_id"] != actor_id:
        return
    # A transient observation from this successful transaction, not
    # issue state or authority to perform the separate lease write.
    state = (
        "Your lease row was active at this transition. "
        if lease["active"]
        else "Your lease row was lapsed at this transition, not active possession. "
    )
    updated["held_lease"] = {
        "generation": lease["generation"],
        "expires_at": lease["expires_at"],
        "active": lease["active"],
        "message": (
            state
            + "Informational only; this observation may be stale, including on replay. "
            "Marking the issue done did not release it. complete_claim with this "
            "generation is a separate deliberate action; do not auto-complete."
        ),
    }


def set_issue_archived(
    conn: sqlite3.Connection, *, actor: dict | None, issue_id: int, archived: bool
) -> dict:
    """Archive (soft-delete) or restore an issue and record the audit fact
    atomically. Same gate as any issue write (visible + creator/assignee/
    delegated/admin). Idempotent: re-archiving an archived issue re-stamps the
    time but records no new event. An agent may not archive an issue another
    account holds (409 claim_held); restoring one ends nobody's work. Raises
    IssueCommandError(404/403/409)."""
    actor = _require_issue_writer(actor)
    with db.transaction(conn, immediate=True):
        actor, before, actor_is_agent = _writer_and_issue(conn, actor, issue_id)
        if archived and before["archived_at"] is None and actor_is_agent:
            reject_agent_end_of_held(conn, actor, issue_id, "archive")
        updated = issues.set_archived(conn, issue_id, archived, commit=False)
        assert updated is not None
        issue_activity.record_archive_change(
            conn,
            actor_id=actor["id"],
            issue_id=issue_id,
            before=before["archived_at"],
            after=updated["archived_at"],
            commit=False,
        )
        return updated


def set_issue_parent(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    parent_id: int | None,
) -> dict:
    """Nest an issue under a parent (parent_id=None clears it) and record the
    'set_parent'/'removed_parent' event atomically. The parent must be one the
    actor can SEE — a hidden parent collapses to the same 'no such parent issue'
    a missing one gives, so a write can't nest under (or probe) a private issue.
    Same write gate as status/assign; validation (self, cycle, existence) runs in
    the command. Raises IssueCommandError(404/403/422). No event when unchanged."""
    actor = _require_issue_writer(actor)
    with db.transaction(conn, immediate=True):
        before = _writable_issue(conn, actor, issue_id)
        if parent_id is not None and not access.can_see_issue(conn, actor, parent_id):
            raise IssueCommandError("invalid", "no such parent issue")
        reason = issues.validate_parent(conn, issue_id, parent_id)
        if reason is not None:
            raise IssueCommandError("invalid", reason)
        updated = issues.set_parent(conn, issue_id, parent_id, commit=False)
        assert updated is not None
        issue_activity.record_parent_change(
            conn,
            actor_id=actor["id"],
            issue_id=issue_id,
            before=before["parent_id"],
            after=parent_id,
            commit=False,
        )
        return updated


def _resolve_write_actor(
    conn: sqlite3.Connection,
    actor: dict | None,
    issue_id: int,
) -> tuple[dict, dict]:
    """Resolve the acting identity and the target issue from LIVE rows, returning
    ``(actor, issue)``.

    The credential is re-read inside the caller's transaction rather than
    trusted from the transport: an account paused, demoted, or deleted between
    request and write must not still write.
    """
    if actor is None:
        raise IssueCommandError("unauthorized", "authentication required")
    live_actor = users.get_user(conn, actor["id"])
    if live_actor is None:
        raise IssueCommandError("forbidden", "actor is no longer available")
    resolved = {**actor, **live_actor}
    if resolved.get("removed_at"):
        raise IssueCommandError("forbidden", "account is removed")
    if resolved.get("paused_at"):
        raise IssueCommandError("forbidden", "account is paused")
    resolved = _require_issue_writer(resolved)
    return resolved, _writable_issue(conn, resolved, issue_id)


def _attach_label(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    label_id: int | None = None,
    label_name: str | None = None,
) -> tuple[dict, bool]:
    """The shared attach write. Returns ``(issue, changed)``.

    Exactly one of ``label_id`` / ``label_name``. The by-name form find-or-creates
    the vocabulary entry INSIDE this transaction, after the write gate — the
    shared vocabulary must never grow on a refused request."""
    with db.transaction(conn, immediate=True):
        resolved, issue = _resolve_write_actor(conn, actor, issue_id)
        if label_name is not None:
            label_id = labels.get_or_create_label(conn, name=label_name, commit=False)[
                "id"
            ]
        if label_id is None or labels.get_label(conn, label_id) is None:
            raise IssueCommandError("invalid", "no such label")
        changed = labels.add_label_to_issue(conn, issue_id, label_id, commit=False)
        if changed:
            issue_activity.record_label_added(
                conn,
                actor_id=resolved["id"],
                issue_id=issue_id,
                label_id=label_id,
                commit=False,
            )
        return issue, changed


def attach_label(
    conn: sqlite3.Connection, *, actor: dict | None, issue_id: int, label_id: int
) -> dict:
    """Attach a label to an issue and record the 'labeled' event atomically. Same
    write gate as status/assign. Idempotent: re-attaching records nothing. Raises
    IssueCommandError(404/403) for the issue gate, (422) for an unknown label.
    Returns the (unchanged) issue row so the caller can reshape it."""
    issue, _ = _attach_label(
        conn,
        actor=actor,
        issue_id=issue_id,
        label_id=label_id,
    )
    return issue


def attach_label_by_name(
    conn: sqlite3.Connection, *, actor: dict | None, issue_id: int, name: str
) -> dict:
    """Attach a label by NAME, find-or-creating the vocabulary entry.

    The browser route lets a user type a label name without a separate
    vocabulary-management step. The find-or-create lives HERE — inside the same
    transaction as the write gate and the audit event, and AFTER it — because a
    refused attach (a viewer, a hidden or nonexistent issue) must not durably
    grow the shared vocabulary. Same gate and idempotency as attach_label.
    Raises IssueCommandError (404/403) for the issue gate, (422) for an empty
    name."""
    name = name.strip()
    if not name:
        raise IssueCommandError("invalid", "label name is required")
    issue, _ = _attach_label(
        conn,
        actor=actor,
        issue_id=issue_id,
        label_name=name,
    )
    return issue


def detach_label(
    conn: sqlite3.Connection, *, actor: dict | None, issue_id: int, label_id: int
) -> dict:
    """Detach a label and record the 'unlabeled' event atomically. Same write gate.
    Raises IssueCommandError(404/403) for the issue gate, (404) when the label isn't
    on this issue."""
    actor = _require_issue_writer(actor)
    with db.transaction(conn, immediate=True):
        issue = _writable_issue(conn, actor, issue_id)
        if not labels.remove_label_from_issue(conn, issue_id, label_id, commit=False):
            raise IssueCommandError("not_found", "label not on this issue")
        issue_activity.record_label_removed(
            conn,
            actor_id=actor["id"],
            issue_id=issue_id,
            label_id=label_id,
            commit=False,
        )
        return issue


def _add_contributor(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    user_id: int,
    require_agent: bool,
) -> tuple[list[dict], bool]:
    """The shared contributor write. Returns ``(contributors, changed)``."""
    with db.transaction(conn, immediate=True):
        resolved, issue = _resolve_write_actor(conn, actor, issue_id)
        # Delegation (require_agent) and a plain contributor add apply the
        # commands' one target rule; delegation answers a missing, a non-agent
        # and a blind account alike.
        _eligible_target(
            conn,
            user_id,
            delegation=require_agent,
            project_id=issue["project_id"],
        )
        changed = contributors_data.add_contributor(
            conn, issue_id, user_id, resolved["id"], commit=False
        )
        if changed and require_agent:
            # A delegation is a coordination write (D6). Charged only when one
            # is made: repeating a delegation that stands records nothing and
            # spends nothing. A refusal here rolls the added row back.
            budgets.charge(conn, resolved, counter=budgets.COORDINATION)
        if changed:
            recorder = (
                issue_activity.record_delegated
                if require_agent
                else issue_activity.record_contributor_added
            )
            recorder(
                conn,
                actor_id=resolved["id"],
                issue_id=issue_id,
                user_id=user_id,
                commit=False,
            )
        return contributors_data.list_contributors(conn, issue_id), changed


def add_contributor(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    user_id: int,
    require_agent: bool = False,
) -> list[dict]:
    """Add a contributor (or, with require_agent, delegate to an agent) and record
    the 'added_contributor'/'delegated' event atomically — the new contributor's
    auto-watch, the audit event, and the membership row land or roll back together.
    Same write gate. Idempotent: re-adding an existing contributor records nothing.
    Raises IssueCommandError(404/403) for the issue gate, (422) for an unknown user
    or (with require_agent) a non-agent target. Returns the contributor list."""
    people, _ = _add_contributor(
        conn,
        actor=actor,
        issue_id=issue_id,
        user_id=user_id,
        require_agent=require_agent,
    )
    return people


def remove_contributor(
    conn: sqlite3.Connection, *, actor: dict | None, issue_id: int, user_id: int
) -> list[dict]:
    """Remove a contributor and record the 'removed_contributor' event atomically.
    Same write gate. Raises IssueCommandError(404/403) for the issue gate, (404)
    when the user isn't a contributor. Returns the remaining contributor list."""
    actor = _require_issue_writer(actor)
    with db.transaction(conn, immediate=True):
        _writable_issue(conn, actor, issue_id)
        if not contributors_data.remove_contributor(
            conn, issue_id, user_id, commit=False
        ):
            raise IssueCommandError("not_found", "not a contributor on this issue")
        issue_activity.record_contributor_removed(
            conn,
            actor_id=actor["id"],
            issue_id=issue_id,
            user_id=user_id,
            commit=False,
        )
        return contributors_data.list_contributors(conn, issue_id)


def link_issues(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    target_ref: str,
    relation: str,
) -> dict:
    """Create a typed dependency (blocks / blocked_by / relates) FROM issue_id to the
    issue named by ``target_ref``, recording the edge AND its audit event in one
    transaction. Before this, dependency writes emitted no activity at all, so an edge
    an agent created over MCP left no attributable trace.

    Same authorization as any issue write: the actor must be a writer (role + scope)
    who may act on issue_id (creator, assignee, delegated contributor, or admin), and
    the TARGET must be an issue the actor can see — a hidden or missing target collapses to the same "no such target issue",
    so a write can't probe a private issue's existence. Idempotent: re-adding an
    identical edge records no second event. Returns issue_id's relationship summary.
    """
    actor = _require_issue_writer(actor)
    with db.transaction(conn, immediate=True):
        _writable_issue(conn, actor, issue_id)
        target = issues.get_by_ref(conn, target_ref)
        if target is None or not access.can_see_issue(conn, actor, target["id"]):
            raise IssueCommandError("invalid", "no such target issue")
        reason, inserted = dependencies.add_link(
            conn,
            from_id=issue_id,
            to_id=target["id"],
            relation=relation,
            created_by=actor["id"],
            commit=False,
        )
        if reason is not None:
            # The direct contradiction (A blocks B while B blocks A) conflicts with
            # existing state; everything else is bad input. Adapters map "conflict"
            # to 409 on REST and 400 on the HTML form, preserving prior behavior.
            kind: ErrorKind = "conflict" if "block each other" in reason else "invalid"
            raise IssueCommandError(kind, reason)
        if inserted:
            issue_activity.record_link_added(
                conn,
                actor_id=actor["id"],
                issue_id=issue_id,
                other_id=target["id"],
                relation=relation,
                commit=False,
            )
        return dependencies.list_links(conn, issue_id, actor=actor)


def unlink_issues(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    issue_id: int,
    target_id: int,
    relation: str,
) -> dict:
    """Remove the typed dependency FROM issue_id toward target_id (addressed by id,
    the form the delete routes use), recording the removal atomically. Same write gate
    as link_issues. Raises not_found with detail "no such relationship" when no such
    edge exists — REST turns that into a 404; the HTML form treats it as an idempotent
    redirect (its buttons only appear for edges that exist). Returns the summary."""
    actor = _require_issue_writer(actor)
    with db.transaction(conn, immediate=True):
        _writable_issue(conn, actor, issue_id)
        removed = dependencies.remove_link(
            conn,
            from_id=issue_id,
            to_id=target_id,
            relation=relation,
            commit=False,
        )
        if not removed:
            raise IssueCommandError("not_found", "no such relationship")
        issue_activity.record_link_removed(
            conn,
            actor_id=actor["id"],
            issue_id=issue_id,
            other_id=target_id,
            relation=relation,
            commit=False,
        )
        return dependencies.list_links(conn, issue_id, actor=actor)
