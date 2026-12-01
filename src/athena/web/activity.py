"""Web routes for the Aegis activity timeline — feed, CSV export, and run views.

Split out of web/router.py (the god-file) to keep each web surface navigable,
following the same one-module-per-area pattern as web/projects.py, web/mentor.py,
web/admin.py, and web/labels.py. Its own APIRouter, mounted by main.py. A thin
client over core.activity — it owns no data. Templates come from web.router
(get_templates reads the Jinja instance main.py injects at startup). The
integer query parse lives in web.browsing.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from athena.core import (
    access,
    activity,
    approval_commands,
    approvals,
    identity,
    run_context,
    run_control_commands,
    undo,
)
from athena.core.deps import get_conn
from athena.mentor import run_learning_commands, run_learnings, spaces
from athena.web.csrf import verify_csrf
from athena.web.browsing import int_or_none
from athena.web.form_errors import BrowserRefusal
from athena.web.router import get_templates

router = APIRouter()


_FEED_PAGE = 50
_EXPORT_LIMIT = 1000
#: The one return target the undo form may name besides the feed: an issue page.
_ISSUE_PAGE = re.compile(r"/aegis/issues/[1-9][0-9]{0,17}")


def _actor_type_or_none(raw: str | None) -> str | None:
    """Normalize the actor-type lens to 'agent', 'human', or None. An unknown value
    (e.g. a hand-edited URL) falls back to no filter rather than erroring — the same
    lenient stance the verb/kind selects take with input outside their option set."""
    value = (raw or "").strip().lower()
    return value if value in ("agent", "human") else None


def _activity_export_url(
    *,
    actor_id: int | None,
    actor_type: str | None,
    verb: str | None,
    kind: str | None,
    target_id: int | None,
    q: str,
) -> str:
    query = {
        "actor": actor_id or "",
        "actor_type": actor_type or "",
        "verb": verb or "",
        "kind": kind or "",
        "target": target_id or "",
        "q": q,
    }
    return f"/aegis/activity.csv?{urlencode(query)}"


@router.get("/aegis/activity", response_class=HTMLResponse)
def activity_feed(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    """The global activity timeline — the browser twin of GET /activity. Like the
    JSON API, the feed is gated by the viewer: an anonymous visitor sees only events
    on public targets, never an event on a private project's issue or a private
    space's page. It runs the SAME data-layer query the API serves, so the two never
    disagree.

    Supports the same filters (actor / verb / target kind) and a cursor (?before=)
    for paging back through history one page at a time."""

    actor_id = int_or_none(request.query_params.get("actor"))
    actor_type = _actor_type_or_none(request.query_params.get("actor_type"))
    before_id = int_or_none(request.query_params.get("before"))
    target_id = int_or_none(request.query_params.get("target"))
    verb = (request.query_params.get("verb") or "").strip() or None
    kind = (request.query_params.get("kind") or "").strip() or None
    q = (request.query_params.get("q") or "").strip()
    if target_id is not None and kind is None:
        return BrowserRefusal(
            "<h1>Invalid activity target filter</h1>", status_code=400
        )

    # Fetch one extra row to know whether an older page exists without a count
    # query; if we got it, there's more — trim it off and remember the cursor. The
    # feed is gated by the viewer (anonymous → public targets only), so an event on a
    # private project's issue / a private space's page never shows to an outsider.
    user = getattr(request.state, "user", None)
    rows = activity.list_activity(
        conn,
        target_kind=kind,
        target_id=target_id,
        actor_id=actor_id,
        actor_is_agent=None if actor_type is None else actor_type == "agent",
        verb=verb,
        search=q,
        before_id=before_id,
        limit=_FEED_PAGE + 1,
        actor=user,
    )
    has_more = len(rows) > _FEED_PAGE
    events = rows[:_FEED_PAGE]
    next_before = events[-1]["id"] if has_more and events else None

    # Which rows may be offered an Undo, computed for the whole page in one query
    # rather than per row. Shape only: whether THIS viewer may perform the inverse
    # is re-decided by the engine when they click, so the affordance is a hint and
    # never the authority.
    already_reversed = activity.reversed_event_ids(conn, [e["id"] for e in events])
    undoable_ids = {
        event["id"]
        for event in events
        if user is not None
        and undo.is_undoable(event)
        and event["id"] not in already_reversed
    }

    return get_templates().TemplateResponse(
        request=request,
        name="aegis/activity.html",
        context={
            "events": events,
            "undoable_ids": undoable_ids,
            "reversed_ids": already_reversed,
            "notice": (request.query_params.get("notice") or "").strip(),
            "error": (request.query_params.get("error") or "").strip(),
            "all_users": activity.distinct_actors(conn, actor=user),
            "all_verbs": activity.distinct_verbs(conn, actor=user),
            "all_kinds": activity.distinct_target_kinds(conn, actor=user),
            "f_actor": actor_id,
            "f_actor_type": actor_type,
            "f_verb": verb,
            "f_kind": kind,
            "f_target": target_id,
            "f_q": q,
            "next_before": next_before,
            "export_url": _activity_export_url(
                actor_id=actor_id,
                actor_type=actor_type,
                verb=verb,
                kind=kind,
                target_id=target_id,
                q=q,
            ),
        },
    )


@router.post("/aegis/activity/{event_id}/undo", dependencies=[Depends(verify_csrf)])
def undo_event_web(
    request: Request,
    event_id: int,
    return_to: str = Form(""),
    conn: sqlite3.Connection = Depends(get_conn),
):
    """Undo one event from the feed — the browser twin of POST /activity/{id}/undo.

    Calls the SAME engine the API does, as the signed-in user, so the browser
    cannot reverse anything the API would refuse. A refusal comes back as a notice
    on the feed rather than an error page: "already undone" and "nothing left to
    undo" are ordinary answers an operator should simply read.

    The issue page posts the same form (U9) with ``return_to`` naming itself, so
    the answer lands where the undo was made. Only an issue page path is
    followed; anything else returns to the feed, so this is never an open
    redirect."""
    user = getattr(request.state, "user", None)
    if user is None:
        return BrowserRefusal(
            '<div class="blocked">Please <a href="/login">sign in</a> to undo.</div>',
            status_code=401,
        )
    back = return_to if _ISSUE_PAGE.fullmatch(return_to) else "/aegis/activity"
    try:
        reversal = undo.undo(conn, user, event_id=event_id)
    except undo.UndoRefused as exc:
        return RedirectResponse(
            f"{back}?{urlencode({'error': str(exc)})}", status_code=303
        )
    except approvals.ApprovalRequired as exc:
        # The inverse is a gated act (undoing a reopen closes the issue). As the
        # REST boundary does, record the ask on the freed connection — the
        # refused undo's transaction has already rolled back — and say so in the
        # page instead of answering with the API's JSON.
        asked = approval_commands.open_request(
            conn,
            actor_id=exc.actor_id,
            action_kind=exc.action_kind,
            target_kind=exc.target_kind,
            target_id=exc.target_id,
            run_id=run_context.get_run_id(),
        )
        notice = (
            f"Nothing was undone yet: undoing event #{event_id} is "
            f"{exc.action_kind}, which needs approval. Requested approval "
            f"#{asked.id}; undo again once an admin approves it."
        )
        return RedirectResponse(
            f"{back}?{urlencode({'notice': notice})}", status_code=303
        )
    except approvals.ApprovalRejected as exc:
        # A sent-back request is answered once (Q3); this page is that answer.
        approval_commands.deliver_sent_back(conn, exc.request)
        return RedirectResponse(
            f"{back}?{urlencode({'error': str(exc)})}", status_code=303
        )
    notice = f"Undid event #{event_id} — recorded as #{reversal['id']}."
    return RedirectResponse(f"{back}?{urlencode({'notice': notice})}", status_code=303)


@router.get("/aegis/activity.csv")
def activity_export_csv(
    request: Request,
    conn: sqlite3.Connection = Depends(get_conn),
):
    """Download the current activity filters as a CSV audit export."""
    actor_id = int_or_none(request.query_params.get("actor"))
    actor_type = _actor_type_or_none(request.query_params.get("actor_type"))
    target_id = int_or_none(request.query_params.get("target"))
    verb = (request.query_params.get("verb") or "").strip() or None
    kind = (request.query_params.get("kind") or "").strip() or None
    q = (request.query_params.get("q") or "").strip()
    if target_id is not None and kind is None:
        return BrowserRefusal(
            "<h1>Invalid activity target filter</h1>", status_code=400
        )

    user = getattr(request.state, "user", None)
    rows = activity.list_activity(
        conn,
        target_kind=kind,
        target_id=target_id,
        actor_id=actor_id,
        actor_is_agent=None if actor_type is None else actor_type == "agent",
        verb=verb,
        search=q,
        limit=_EXPORT_LIMIT,
        actor=user,
    )
    return Response(
        activity.to_csv(rows),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="athena-activity.csv"'},
    )


@router.get("/aegis/activity/runs", response_class=HTMLResponse)
def activity_runs(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    """The run-timeline view — the browser twin of GET /activity/runs. It reads one
    actor's recent activity reconstructed into runs (work sessions) from the SAME
    data-layer function the API serves, so the two never disagree. A run is a derived
    lens over the append-only trail, not a stored thing (see reconstruct_runs).

    Requires picking an actor (?actor=N) — a "runs" view mixing actors is meaningless,
    since a run is by definition one actor's uninterrupted stretch. With no actor it
    renders the picker and a hint; an unknown actor renders empty."""

    actor_id = int_or_none(request.query_params.get("actor"))
    user = getattr(request.state, "user", None)
    visible_actors = activity.distinct_actors(conn, actor=user)
    selected_actor = next(
        (candidate for candidate in visible_actors if candidate["id"] == actor_id),
        None,
    )
    runs = (
        activity.reconstruct_runs(conn, actor_id=actor_id, actor=user)
        if selected_actor is not None and actor_id is not None
        else []
    )
    # Each traced event with its trace_id, for the row's link (O5).
    runs = [
        {**run, "events": activity.with_traces(conn, run["events"])} for run in runs
    ]
    return get_templates().TemplateResponse(
        request=request,
        name="aegis/activity_runs.html",
        context={
            "all_users": visible_actors,
            "f_actor": actor_id,
            "selected_actor": selected_actor,
            "runs": runs,
        },
    )


@router.get("/aegis/activity/runs/{run_id}/lineage", response_class=HTMLResponse)
def activity_run_lineage(
    run_id: str, request: Request, conn: sqlite3.Connection = Depends(get_conn)
):
    """The lineage view for one tagged run — the browser twin of
    GET /activity/runs/{run_id}/lineage. Renders the run's causal tree from the SAME
    reconstruction the API serves: the originating goal down to it (ancestors), the run
    with its events, and the runs it spawned (descendants). Reads are gated by the
    viewer's visibility (an event on a target they can't see is dropped); a run with no
    visible events — or no such run — is a 404, so its existence never leaks."""
    user = getattr(request.state, "user", None)
    lineage = activity.run_lineage(conn, run_id, actor=user)
    if lineage is None:
        return BrowserRefusal("<h1>No such run</h1>", status_code=404)
    # Each traced event with its trace_id, for the row's link (O5).
    lineage["run"]["events"] = activity.with_traces(conn, lineage["run"]["events"])
    fork_contracts = []
    for event in lineage["run"]["events"]:
        contract = activity.run_fork_contract(
            conn,
            run_id,
            fork_from_event_id=event["id"],
            fork_run_id=f"{run_id}:fork-{event['id']}",
            actor=user,
        )
        if contract is not None:
            fork_contracts.append(contract)
    # The issues this run actually touched, each with its runbook if it has one.
    # This is where "record what you learned" belongs: looking at what a run did is
    # exactly the moment an operator knows what the next one should be told.
    learning_issues = []
    seen_issue_ids: set[int] = set()
    for event in lineage["run"]["events"]:
        if event["target_kind"] != "issue" or event["target_id"] in seen_issue_ids:
            continue
        seen_issue_ids.add(event["target_id"])
        runbook = run_learnings.get_runbook(conn, event["target_id"])
        learning_issues.append(
            {
                "id": event["target_id"],
                "runbook": runbook
                if runbook is not None
                and access.can_see_page(conn, user, int(runbook["id"]))
                else None,
            }
        )
    # The Run Controls panel: visible to admins and the run's bound agent, and
    # nobody else — readable_controls already collapses everyone else to an
    # empty list, so this page never becomes a side channel for operator intent.
    # A run id outside the strict addressable form (possible for old lenient
    # header values) simply has no controls rather than failing the page.
    controls: list[dict] = []
    if user is not None:
        try:
            controls = run_control_commands.readable_controls(
                conn, actor=user, run_id=run_id
            )
        except run_control_commands.RunControlCommandError:
            controls = []
    can_create_control = user is not None and identity.is_admin(user)
    return get_templates().TemplateResponse(
        request=request,
        name="aegis/run_lineage.html",
        context={
            "lineage": lineage,
            "fork_contracts": fork_contracts,
            "learning_issues": learning_issues,
            "spaces": spaces.list_spaces(conn, access.visible_space_filter(conn, user)),
            "notice": (request.query_params.get("notice") or "").strip(),
            "error": (request.query_params.get("error") or "").strip(),
            "can_record_learning": user is not None,
            "controls": controls,
            "can_create_control": can_create_control,
            # A fresh key per render, so a double-submitted form records one
            # control instead of two (the same single-flight contract the API
            # offers, minted here because a browser form cannot mint its own).
            "control_form_key": secrets.token_hex(16) if can_create_control else "",
            "control_kinds": run_control_commands.CONTROL_KIND_CHOICES,
        },
    )


@router.post(
    "/aegis/activity/runs/{run_id}/controls",
    dependencies=[Depends(verify_csrf)],
)
def create_run_control_web(
    run_id: str,
    request: Request,
    kind: str = Form(""),
    payload: str = Form(""),
    ttl_seconds: str = Form(""),
    idempotency_key: str = Form(""),
    conn: sqlite3.Connection = Depends(get_conn),
):
    """Record a control request from the run page — the browser twin of
    POST /run-controls, through the same command.

    The hidden idempotency_key was minted when the form rendered, so a
    double-click or browser resubmit replays the recorded control instead of
    filing a second one — the same single-flight contract the API offers."""
    user = getattr(request.state, "user", None)
    if user is None:
        return BrowserRefusal(
            '<div class="blocked">Please <a href="/login">sign in</a> to issue a'
            " run control.</div>",
            status_code=401,
        )
    back = f"/aegis/activity/runs/{quote(run_id, safe='')}/lineage"
    # This is a WRITE, so the lenient filter-parsing stance does not apply: a
    # ttl the operator typed but Athena cannot read must refuse, never silently
    # become the default lifetime (the API 422s the same input).
    ttl_text = (ttl_seconds or "").strip()
    parsed_ttl: int | None = None
    if ttl_text:
        parsed_ttl = int_or_none(ttl_text)
        if parsed_ttl is None:
            return RedirectResponse(
                f"{back}?{urlencode({'error': 'ttl_seconds must be a whole number of seconds'})}",
                status_code=303,
            )
    try:
        control = run_control_commands.create_control(
            conn,
            actor=user,
            run_id=run_id,
            kind=kind.strip(),
            payload=payload,
            ttl_seconds=parsed_ttl,
            idempotency_key=idempotency_key.strip() or None,
        )
    except run_control_commands.RunControlCommandError as exc:
        return RedirectResponse(
            f"{back}?{urlencode({'error': exc.detail})}", status_code=303
        )
    notice = (
        f"Recorded the {control['kind']} request. The run's agent is told on "
        "the next answer Athena gives it, and cannot complete a claim under "
        "this run before it acknowledges; nothing has been changed or stopped."
    )
    return RedirectResponse(f"{back}?{urlencode({'notice': notice})}", status_code=303)


@router.post(
    "/aegis/activity/runs/{run_id}/learnings",
    dependencies=[Depends(verify_csrf)],
)
def record_run_learning_web(
    run_id: str,
    request: Request,
    issue_id: int = Form(...),
    summary: str = Form(""),
    space_id: str = Form(""),
    conn: sqlite3.Connection = Depends(get_conn),
):
    """Promote a learning from the run view — the browser twin of
    POST /issues/{id}/learnings, through the same command.

    Explicit by construction: this only ever runs because a human filled in the
    form and submitted it. Nothing about finishing a run promotes anything."""
    user = getattr(request.state, "user", None)
    if user is None:
        return BrowserRefusal(
            '<div class="blocked">Please <a href="/login">sign in</a> to record a'
            " learning.</div>",
            status_code=401,
        )
    back = f"/aegis/activity/runs/{quote(run_id, safe='')}/lineage"
    try:
        result = run_learning_commands.record_learning(
            conn,
            actor=user,
            issue_id=issue_id,
            summary=summary,
            run_id=run_id,
            space_id=int_or_none(space_id),
        )
    except run_learning_commands.LearningError as exc:
        return RedirectResponse(
            f"{back}?{urlencode({'error': exc.detail})}", status_code=303
        )
    notice = (
        f'Started the runbook "{result["page"]["title"]}".'
        if result["created"]
        else f'Added to "{result["page"]["title"]}".'
    )
    return RedirectResponse(f"{back}?{urlencode({'notice': notice})}", status_code=303)
