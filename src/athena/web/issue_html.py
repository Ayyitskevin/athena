"""HTML helpers shared by the issue browser routes.

The list and detail pages and the action forms both render the same detail
page and the same command refusal. Those helpers are public so the route
modules do not import private names from each other.
"""

from __future__ import annotations

import html
import sqlite3

from fastapi import Request
from fastapi.responses import HTMLResponse

from athena.aegis import (
    claim_handoffs,
    comments,
    contributors,
    dependencies,
    issue_commands,
    issues,
    leases,
    projects,
    rollups,
    sprints,
    statuses,
)
from athena.core import (
    access,
    activity,
    attachments,
    event_sources,
    identity,
    labels,
    links,
    notifications,
    undo,
    users,
)
from athena.web import live
from athena.web.form_errors import BrowserRefusal, is_htmx
from athena.web.render import render_comment, render_issue_body
from athena.web.router import get_templates


def issue_command_response(
    exc: issue_commands.IssueCommandError,
) -> HTMLResponse:
    """Translate a shared issue-command rejection at the HTML boundary."""
    status_code = {
        "unauthorized": 401,
        "forbidden": 403,
        "not_found": 404,
        "invalid": 400,
        "conflict": 409,
    }[exc.kind]
    css_class = (
        "blocked" if exc.kind in {"unauthorized", "forbidden", "conflict"} else "error"
    )
    return BrowserRefusal(
        f'<div class="{css_class}">{html.escape(exc.detail.capitalize())}.</div>',
        status_code=status_code,
    )


def authorize_issue_write(conn, issue_id, user):
    """Return (issue, None) if the session user may modify this issue, else
    (None, HTMLResponse) with the right status. 404 if no such issue, 403 if the
    user is neither its creator nor its current assignee. Delegates to the shared
    command policy owner; the 401 (logged-out) check stays at each call site."""
    try:
        return issue_commands.get_writable_issue(
            conn, actor=user, issue_id=issue_id
        ), None
    except issue_commands.IssueCommandError as exc:
        return None, issue_command_response(exc)


def issue_visible_or_404(conn, issue_id, user):
    """Return (issue, None) if the user may SEE this issue, else (None, 404 response).
    The visibility-ONLY gate for additive web writes (comments, attachments) and the
    personal watch toggle — any writer may act on a VISIBLE issue, so this stops short of
    the creator/assignee check authorize_issue_write applies. A hidden issue reads as
    "not found", so its existence never leaks through a write path."""
    issue = issues.get_issue(conn, issue_id)
    if issue is None or not access.can_see_project_or_backlog(
        conn, user, issue["project_id"]
    ):
        return None, BrowserRefusal(
            '<div class="error">Issue not found.</div>', status_code=404
        )
    return issue, None


def issue_form_refusal(
    request: Request,
    conn: sqlite3.Connection,
    issue_id: int,
    message: str,
    *,
    status_code: int = 400,
    typed: dict | None = None,
) -> HTMLResponse:
    """A form on the issue page was refused: the page again, with ``message``
    at the top and what was typed back in its fields (U11).

    Only for a viewer who may see the issue. Anyone else, and an htmx request
    (which swaps a fragment), gets the same words as the bare fragment always
    said, through ``BrowserRefusal`` — so a hidden issue and a missing one still
    answer alike, and the status code is the one the route always answered."""
    fragment = f'<div class="error">{html.escape(message)}</div>'
    user = getattr(request.state, "user", None)
    issue = issues.get_issue(conn, issue_id)
    if (
        is_htmx(request)
        or issue is None
        or not access.can_see_project_or_backlog(conn, user, issue["project_id"])
    ):
        return BrowserRefusal(fragment, status_code=status_code)
    return render_issue_detail(
        request,
        conn,
        issue,
        extra={"error": message, "typed": typed or {}},
        status_code=status_code,
    )


#: The most of a ``notice``/``error`` query value the issue page shows. The
#: messages its own forms return are a sentence or two; a crafted link gets no
#: more than this, escaped, in a banner that wraps.
REFLECTED_MESSAGE_MAX_CHARS = 300


def _reflected(request: Request, name: str) -> str:
    return (request.query_params.get(name) or "").strip()[:REFLECTED_MESSAGE_MAX_CHARS]


def supervision_context(
    request: Request, conn: sqlite3.Connection, issue: dict, *, trail: list[dict]
) -> dict:
    """What the supervision block reads (aegis/partials/issue_supervision.html):
    the page builds it once, and the block's own poll builds it alone (U12)."""
    user = getattr(request.state, "user", None)
    return {
        "issue": issue,
        # Each traced event with its trace_id, for the row's link (O5).
        "activity": activity.with_traces(conn, trail),
        "users": users.list_users(conn),
        "open_claim_handoff": claim_handoffs.get_open_handoff(conn, issue["id"]),
        # The Claim card reads the lease, never the assignee: the same row
        # GET /issues/{id}/lease serves (expired rows included, active=False, so
        # a lapsed lease still names its last holder). Gated by the same
        # visibility check that read applies, so the card can never show a
        # holder to a viewer the REST read would answer 404.
        "lease": (
            leases.get_lease(conn, issue["id"])
            if access.can_see_project_or_backlog(conn, user, issue["project_id"])
            else None
        ),
        "is_admin": user is not None and identity.is_admin(user),
        "live": live.issue_supervision(request, issue["id"]),
    }


def render_issue_supervision(request: Request, conn: sqlite3.Connection, issue: dict):
    """The supervision block alone: what its poll swaps in (U12)."""
    user = getattr(request.state, "user", None)
    trail = activity.list_activity(
        conn, target_kind="issue", target_id=issue["id"], actor=user
    )
    return get_templates().TemplateResponse(
        request=request,
        name="aegis/partials/issue_supervision.html",
        context=supervision_context(request, conn, issue, trail=trail),
    )


def render_issue_detail(
    request: Request,
    conn: sqlite3.Connection,
    issue: dict,
    *,
    extra: dict | None = None,
    status_code: int = 200,
):
    """Assemble the issue-detail page. One place builds the context so the normal
    view and the warn-on-close re-render can never drift on what the page needs.
    `extra` overlays warning state (e.g. the open blockers banner) without the
    caller re-listing every base key."""
    issue_id = issue["id"]
    user = getattr(request.state, "user", None)
    can_write = user is not None and identity.can_write(user)
    can_modify = user is not None and can_write and issues.can_act_on(conn, issue, user)
    comment_rows = comments.list_comments(conn, issue_id)
    for comment in comment_rows:
        comment["body_html"] = render_comment(conn, comment["body"])
    # Gate children by viewer visibility (a child can sit in a private project the
    # viewer isn't in), matching the JSON API — else the detail page leaks it.
    visible_project_ids = access.visible_project_filter(conn, user)
    children = issues.list_children(
        conn, issue_id, visible_project_ids=visible_project_ids
    )
    visible_projects = projects.list_projects(conn, visible_project_ids)
    visible_project_names = {
        project["id"]: project["name"] for project in visible_projects
    }
    placement_sprints = [
        {**sprint, "project_name": visible_project_names[sprint["project_id"]]}
        for sprint in sprints.list_sprints(conn)
        if sprint["project_id"] in visible_project_names
    ]
    # This issue's own audit trail (newest first) — the same data-layer read
    # the REST feed serves, scoped to this target.
    trail = activity.list_activity(
        conn, target_kind="issue", target_id=issue_id, actor=user
    )
    offered = undo.offer(conn, user, trail) if can_write else None

    creator = (
        users.get_user(conn, issue["created_by"]) if issue.get("created_by") else None
    )
    context = {
        "issue": issue,
        # Who, not which row (K3.2): the page said "Created By 1".
        "created_by_name": creator["name"] if creator else None,
        "body_html": render_issue_body(
            conn, issue["body"], actor=user, issue_id=issue_id
        ),
        # "Referenced by" hides sources in projects/spaces the viewer can't see.
        "backlinks": links.backlinks(conn, "issue", issue_id, actor=user),
        # Typed dependencies, gated like the backlinks: a blocks/relates edge to an
        # issue in a private project the viewer can't see is dropped, so its key/title
        # never leaks through this issue's relationship list.
        "links": dependencies.list_links(conn, issue_id, actor=user),
        "comments": comment_rows,
        "attachments": attachments.list_for(conn, "issue", issue_id),
        # The types the download route serves inline — the template offers a
        # thumbnail and an embed snippet for exactly these, so the affordance
        # and the actual behaviour come from one list.
        "inline_image_types": attachments.INLINE_CONTENT_TYPES,
        "is_watching": user is not None
        and notifications.is_watching(conn, user["id"], "issue", issue_id),
        "contributors": contributors.list_contributors(conn, issue_id),
        "issue_labels": labels.labels_for_issue(conn, issue_id),
        "all_labels": labels.list_labels(conn),
        "all_projects": visible_projects,
        # Paired placement can target any sprint in a project the viewer may see.
        # Project names keep the no-JavaScript selector unambiguous without leaking
        # private project vocabulary.
        "placement_sprints": placement_sprints,
        # The sprint the issue is currently in (for the read-view label), or None.
        "issue_sprint": (
            sprints.get_sprint(conn, issue["sprint_id"])
            if issue.get("sprint_id")
            else None
        ),
        "issue_statuses": statuses.list_statuses(conn, issue["project_id"]),
        # Only render the parent if the viewer may see it — a parent in a private
        # project the viewer isn't in renders as none (no key/title leak), the same as
        # if it were unset.
        "parent": (
            issues.get_issue(conn, issue["parent_id"])
            if issue.get("parent_id")
            and access.can_see_issue(conn, user, issue["parent_id"])
            else None
        ),
        "children": children,
        # One owner for the number: the same rollup the embed resolves, so the
        # page and a dashboard-in-a-page can never disagree about progress.
        "rollup": rollups.child_rollup(
            conn, issue_id, visible_project_ids=visible_project_ids
        ),
        "can_modify": can_modify,
        "can_write": can_write,
        # Admins may moderate (delete) any comment, not just their own — drives the
        # per-comment Delete control the same way the server-side override gates it.
        # Who holds the work, the run, the last event, the viewer's role and
        # the block's poll (U12): one builder, shared with the block's refresh.
        **supervision_context(request, conn, issue, trail=trail),
        # Undo where the operator looks (U9): the History list offers it for the
        # newest undoable event of THIS trail, when the undo engine would accept
        # it from this viewer now (undo.offer: shape, not yet reversed, and the
        # inverse command's own write gate and still-in-force checks), and for
        # no older event when it would not. The form is the
        # activity page's own post, which comes back here; the engine still
        # decides on the click.
        "undoable_ids": {offered["id"]} if offered is not None else set(),
        "reversed_ids": activity.reversed_event_ids(
            conn, [event["id"] for event in trail]
        ),
        "undo_return_to": f"/aegis/issues/{issue_id}",
        # Hosts Athena was told to expect events from. The trail links a forge
        # URL only when its host is one of these — otherwise anyone holding a
        # source secret could plant an arbitrary outbound link on an issue.
        "forge_hosts": event_sources.registered_hosts(conn),
        # The outcome of a form that returned here (a lease release, an undo):
        # plain text from the URL, capped and rendered through autoescape.
        "notice": _reflected(request, "notice"),
        "error": _reflected(request, "error"),
        # What a refused form on this page had in it (issue_form_refusal), put
        # back in that form's fields. Empty on an ordinary view.
        "typed": {},
    }
    if extra:
        context.update(extra)
    return get_templates().TemplateResponse(
        request=request,
        name="aegis/issue_detail.html",
        context=context,
        status_code=status_code,
    )
