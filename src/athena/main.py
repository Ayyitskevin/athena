"""The Athena web application: a thin FastAPI layer over core and the modules.

`create_app()` is an *application factory* — call it to build a fresh app.
Tests call it with a throwaway database; the server calls it once for real.
No global app state, no surprises.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager
import functools
import hashlib
import os
import logging
import secrets
from pathlib import Path
import sqlite3
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.openapi.docs import (
    get_redoc_html,
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import escape
from starlette._utils import get_route_path

from athena import __version__ as athena_version
from athena import background
from athena.request_log import RequestLogMiddleware
from athena import config
from athena.aegis import api as aegis_api
from athena.aegis import budget_exhaustion_commands
from athena.aegis import automation as aegis_automation
from athena.aegis import fleet_attention_api as aegis_fleet_attention_api
from athena.aegis import metrics_api as aegis_metrics_api
from athena.aegis import operator_push as aegis_operator_push
from athena.aegis import notification_priority_api as aegis_notification_priority_api
from athena.aegis import notification_state_api as aegis_notification_state_api
from athena.aegis import automation_api as aegis_automation_api
from athena.aegis import delegations_api as aegis_delegations_api
from athena.aegis import desk_api as aegis_desk_api
from athena.workflows import fleet_assign_api as workflows_fleet_assign_api
from athena.workflows import playbook_api as workflows_playbook_api
from athena.workflows import workspace_search_api as workflows_workspace_search_api
from athena.aegis import dispatch_api as aegis_dispatch_api
from athena.aegis import forge_api as aegis_forge_api
from athena.web import chips, form_errors as web_form_errors, render
from athena.web.nav import NavCounts
from athena.aegis import embeds_api as aegis_embeds_api
from athena.aegis import filters_api as aegis_filters_api
from athena.aegis import fleet_metrics_api as aegis_fleet_metrics_api
from athena.aegis import fleet_work_api as aegis_fleet_work_api
from athena.aegis import sprints_api as aegis_sprints_api
from athena.aegis import work_context_api as aegis_work_context_api
from athena.core import (
    account_leases,
    activity,
    agent_runs_api,
    activity_api,
    approval_commands,
    approvals,
    approvals_api,
    answerability_api,
    attachments_api,
    budget_commands,
    budgets,
    db,
    deployment,
    deps,
    identity,
    security_event_commands,
    security_events,
    events_api,
    feed_observers,
    fleet_seats_api,
    notifications_api,
    parked,
    trace_context,
    provenance,
    rate_limits,
    refusals,
    run_context,
    run_controls_api,
    search_api,
    security_api,
    sessions,
    idempotency_api,
    idempotency_commands,
    tokens_api,
    undo,
    users,
    users_api,
    webhooks,
    webhooks_api,
    workers_api,
)
from athena.aegis import issue_undo as aegis_issue_undo
from athena.aegis import lease_commands as aegis_lease_commands
from athena.aegis import lease_lapse_commands as aegis_lease_lapse_commands
from athena.mentor import api as mentor_api
from athena.mentor import learnings_api as mentor_learnings_api
from athena.mentor import page_undo as mentor_page_undo
from athena.web import activity as web_activity
from athena.web import admin as web_admin
from athena.web import admin_agents as web_admin_agents
from athena.web import admin_automation as web_admin_automation
from athena.web import admin_security as web_admin_security
from athena.web import issue_actions as web_issue_actions
from athena.web import issue_discussion as web_issue_discussion
from athena.web import issues as web_issues
from athena.web import live as web_live
from athena.web import auth as web_auth
from athena.web import boards as web_boards
from athena.web import filters as web_filters
from athena.web import fleet_metrics as web_fleet_metrics
from athena.web import labels as web_labels
from athena.web import mentor as web_mentor
from athena.web import mentor_graph as web_mentor_graph
from athena.web import mentor_pages as web_mentor_pages
from athena.web import mentor_spaces as web_mentor_spaces
from athena.web import projects as web_projects
from athena.web import work_context as web_work_context
from athena.web import init_templates, palette as web_palette, router as web_router
from athena import middleware as athena_middleware
from athena.agent_openapi import AGENT_OPENAPI_URL, AgentDocument, Transport
from athena.middleware import (
    SECURITY_HEADERS,
    DeploymentBoundaryMiddleware,
    IdempotencyMiddleware,
    RefusalTraceMiddleware,
    RequestBodyLimitMiddleware,
    RequestConnectionMiddleware,
    RunContextMiddleware,
    SignedInboundRateLimitMiddleware,
    SlowRequestLogMiddleware,
    _BrowserSessionRequired,
    _is_signed_inbound,
    _require_browser_session,
    content_security_policy,
    mark_response_non_final,
)


_logger = logging.getLogger("athena")

# The middleware facts the agent OpenAPI document declares (agent_openapi.py),
# wired here so that module never imports the middleware itself.
AGENT_TRANSPORT = Transport(
    browser_session=_require_browser_session,
    idempotency_key_accepted=athena_middleware.idempotency_key_accepted,
    max_idempotency_key_bytes=athena_middleware._MAX_IDEMPOTENCY_KEY_BYTES,
    run_headers=(
        athena_middleware.RUN_HEADER,
        athena_middleware.PARENT_RUN_HEADER,
        athena_middleware.FORK_FROM_EVENT_HEADER,
    ),
)


def _configure_logging() -> None:
    """Make Athena's own logs visible without depending on the caller's setup.

    Sets the "athena" logger to config.LOG_LEVEL and attaches a stream handler once (the
    guard keeps the many apps a test suite builds from stacking handlers). An
    unconfigured root logger otherwise only surfaces WARNING+, hiding the startup and
    background-loop INFO lines this observability pass adds. Records still propagate, so
    pytest's caplog and any host logging config keep seeing them; under uvicorn (which
    adds no root handler) this is the single emitter, so no double lines."""
    _logger.setLevel(getattr(logging, config.LOG_LEVEL, logging.INFO))
    if not _logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        _logger.addHandler(handler)


# Emit the startup line about cookies at most once per process, no matter how many
# apps a test suite serves. Flipped true the first time a lifespan logs it.
_cookie_secure_warned = False


def _log_cookie_notice(*, launched: bool) -> None:
    """Say, once per process and at the start of serving, what is true of cookies.

    Not at app construction: every process that imports this module builds an
    app (the launcher before its own, the doctor, a test), and none of those is
    a start. A cookie set on a request that arrives over HTTPS carries the
    Secure flag whatever ATHENA_COOKIE_SECURE says (web/auth.py), so the setting
    only matters behind a TLS-terminating proxy, and athena-serve, which serves
    direct HTTP and has no HTTPS mode, refuses it."""
    global _cookie_secure_warned
    if _cookie_secure_warned:
        return
    _cookie_secure_warned = True
    if launched:
        _logger.info(
            "cookies: athena-serve serves direct HTTP, so session and CSRF cookies "
            "carry no Secure flag; it refuses ATHENA_COOKIE_SECURE and has no "
            "HTTPS mode"
        )
    elif not config.COOKIE_SECURE:
        _logger.warning(
            "Session/CSRF cookies are marked Secure only on requests that arrive "
            "over HTTPS (ATHENA_COOKIE_SECURE is off); a raw-factory deployment "
            "behind a TLS-terminating proxy must set ATHENA_COOKIE_SECURE=1, and "
            "athena-serve refuses it (it serves direct HTTP only)"
        )


_CACHEABLE_REQUEST_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_SESSION_SENSITIVE_PATH_ROOTS = ("/auth", "/login", "/logout", "/settings")


def _path_matches_root(path: str, root: str) -> bool:
    return path == root or path.startswith(root + "/")


#: The roots of the pages a person's browser asks for. A parked route under
#: one answers the refused page inside the shell; any other answers JSON.
_PAGE_ROOTS = ("/aegis", "/admin", "/mentor")


def _parked_response(request: Request, name: str) -> Response:
    """What a parked subsystem's route answers (operator specification O3.1):
    410, code ``parked``, saying why and what to use instead."""
    body = parked.refusal(name)
    path = get_route_path(request.scope)
    if not any(_path_matches_root(path, root) for root in _PAGE_ROOTS):
        return JSONResponse(status_code=410, content=body)
    back = web_form_errors.back_link(request)
    if parked.route_subsystem(urlsplit(back).path) is not None:
        # The section's own index is parked too (/admin/automation): home.
        back = "/"
    return web_form_errors.BrowserRefusal(
        f'<div class="error">{escape(body["detail"])}</div>',
        status_code=410,
        back=back,
    )


def _append_vary(response: Response, *dimensions: str) -> None:
    """Add cache-key dimensions while preserving every existing Vary value."""
    existing = [
        dimension.strip()
        for value in response.headers.getlist("vary")
        for dimension in value.split(",")
        if dimension.strip()
    ]
    seen = {dimension.casefold() for dimension in existing}
    if "*" in seen:
        return
    for dimension in dimensions:
        folded = dimension.casefold()
        if folded not in seen:
            existing.append(dimension)
            seen.add(folded)
    if existing:
        response.headers["Vary"] = ", ".join(existing)


# How long a browser may keep a packaged static asset. Long, because the URL
# carries a build fingerprint (see static_version): a changed file is a changed
# URL, so a stale copy is unreachable rather than merely old. `immutable` tells the
# browser not to revalidate even on reload.
STATIC_CACHE_CONTROL = "public, max-age=31536000, immutable"


def static_version(static_dir: Path) -> str:
    """A short fingerprint of the packaged static assets, computed once at startup.

    Appended to every static URL the templates emit, so a released change to
    styles.css or the vendored htmx bundle reaches browsers that are holding a
    year-long cached copy of the old one. Content-based rather than a version
    number, because the version does not change on every asset edit and a wrong
    answer here is a user staring at a stale stylesheet.

    No build chain (VISION rule 4): this is a hash over the files themselves, taken
    at startup. Editing a static file while the server runs therefore does not
    change the fingerprint until it restarts — which is the documented trade for
    not having a watcher, and is invisible in the deployments Athena supports,
    where the files change only when the package does.
    """
    digest = hashlib.sha256()
    for path in sorted(static_dir.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(static_dir).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def _apply_private_cache_policy(request: Request, response: Response) -> None:
    """Prevent shared or browser caches from retaining sensitive responses."""
    # Packaged static assets are the same bytes for every caller and disclose
    # nothing, so they are exempt: marking them `private, no-store` because the
    # browser happened to send a session cookie made every page load re-fetch the
    # stylesheet, the htmx bundle and the confirm script. They are cached hard and
    # busted by URL instead.
    if _path_matches_root(request.url.path, "/static"):
        response.headers.setdefault("Cache-Control", STATIC_CACHE_CONTROL)
        return
    request_has_cookie = "cookie" in request.headers
    response_sets_cookie = "set-cookie" in response.headers
    session_path = any(
        _path_matches_root(request.url.path, root)
        for root in _SESSION_SENSITIVE_PATH_ROOTS
    )
    identity_request = any(
        header in request.headers for header in ("authorization", "x-athena-actor")
    )
    attachment_request = _path_matches_root(request.url.path, "/attachments")
    content_disposition = response.headers.get("content-disposition", "")
    download_response = (
        content_disposition.partition(";")[0].strip().casefold() == "attachment"
    )
    mutating_request = request.method not in _CACHEABLE_REQUEST_METHODS

    if not (
        request_has_cookie
        or response_sets_cookie
        or session_path
        or identity_request
        or attachment_request
        or download_response
        or mutating_request
    ):
        return

    vary: list[str] = []
    if request_has_cookie or response_sets_cookie or session_path:
        vary.append("Cookie")
    if identity_request or attachment_request:
        vary.extend(
            (
                "Authorization",
                "X-Athena-Actor",
            )
        )

    response.headers["Cache-Control"] = "private, no-store"
    _append_vary(response, *vary)


def _attach_security_headers(
    response: Response, *, is_https: bool = False, nonce: str | None = None
) -> Response:
    for name, value in SECURITY_HEADERS.items():
        if name == "Content-Security-Policy" and nonce is not None:
            response.headers.setdefault(name, content_security_policy(nonce))
            continue
        response.headers.setdefault(name, value)
    # Emit HSTS when the operator declared HTTPS (COOKIE_SECURE) OR the request actually
    # arrived over TLS. The scheme check auto-covers a direct-HTTPS deploy; behind a
    # TLS-terminating proxy the scheme is http, so COOKIE_SECURE remains the switch there.
    # This only ever ADDS HSTS on a real HTTPS request — it never sends it over plain http.
    if config.COOKIE_SECURE or is_https:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
        )
    return response


#: Overrides for the dependencies of the shared routes, FastAPI's
#: ``app.dependency_overrides`` for every app in this process at once. A test
#: sets one with ``monkeypatch.setitem(main.SITE_DEPENDENCY_OVERRIDES, dep, fake)``;
#: nothing in the product reads or writes it.
SITE_DEPENDENCY_OVERRIDES: dict[Callable[..., Any], Callable[..., Any]] = {}


class _SiteOverrides:
    """What the shared routes ask for overrides (FastAPI reads the attribute)."""

    dependency_overrides = SITE_DEPENDENCY_OVERRIDES


class _OverridesAreSiteWide(dict):
    """``app.dependency_overrides`` of an Athena app: empty, and it says why.

    The routes are shared by every app in the process (:func:`_site_router`),
    so one app's mapping could not reach them, and an override that is silently
    ignored is a test that proves nothing. Setting one here is refused with the
    place that works."""

    def __setitem__(self, key: Any, value: Any) -> None:
        raise TypeError(
            "Athena's routes are shared across app instances, so "
            "app.dependency_overrides does not reach them; set the override in "
            "athena.main.SITE_DEPENDENCY_OVERRIDES (monkeypatch.setitem)"
        )


@functools.cache
def _site_templates() -> Jinja2Templates:
    """The Jinja environment, built once per process.

    Its filters, globals and compiled templates are the package's own and the
    same for every app, so apps share it as they share the routes
    (:func:`_site_router`): a second app renders a page without compiling it
    again."""
    package_root = Path(__file__).resolve().parent
    templates = Jinja2Templates(directory=package_root / "templates")
    # Forge event details carry a URL supplied by an outside system. The filter
    # links it only when its host belongs to a registered source; a template that
    # passes no hosts renders inert text, so a surface that has not opted in
    # degrades to today's behavior rather than breaking.
    templates.env.filters["forge_detail"] = render.render_forge_detail
    # A completion report is agent-written data (U9): these split a claim_completed
    # row into its header and the parsed report the shared partial renders.
    templates.env.filters["completion_parts"] = render.completion_parts
    templates.env.filters["claim_words"] = render.claim_words
    templates.env.filters["completion_header"] = render.completion_header
    # Chip tone mapping (design system: docs/DESIGN_SYSTEM.md). Presentation-only,
    # no database access — see chips.py for which domains are exact vs. best-effort.
    templates.env.filters["status_tone"] = chips.status_tone
    templates.env.filters["category_tone"] = chips.category_tone
    templates.env.filters["priority_tone"] = chips.priority_tone
    templates.env.filters["checkin_tone"] = chips.checkin_tone
    templates.env.filters["health_tone"] = chips.health_tone
    templates.env.filters["token_tone"] = chips.token_tone
    templates.env.filters["sprint_tone"] = chips.sprint_tone
    templates.env.filters["ci_tone"] = chips.ci_tone
    # The static fingerprint, computed once per process rather than per render.
    # Templates append it to every /static URL so a released asset change reaches
    # a browser holding a year-long cached copy (see STATIC_CACHE_CONTROL).
    templates.env.globals["static_version"] = static_version(package_root / "static")
    # The navigation badge's refresh contract (U12), built per request by the
    # shell; see web/live.py.
    templates.env.globals["nav_live"] = web_live.nav
    # Whether a subsystem is parked (O3.1), read at render time: the cockpit
    # stops linking to a parked subsystem and links again once it is unparked.
    templates.env.globals["parked"] = parked.is_parked
    # Where a recorded trace opens (O5): None without ATHENA_TRACE_URL_TEMPLATE.
    templates.env.globals["trace_url"] = trace_context.trace_url
    return templates


@functools.cache
def _site_router() -> APIRouter:
    """Every router Athena serves, included once per process.

    FastAPI works out a route's dependency graph, its parameter and response
    models and its path pattern per *included* router object, on the first
    request that reaches it: about 0.6 s for Athena's routes. Including the
    routers into each app made every app pay that again, which one served
    process never notices and a test suite that builds seven thousand apps
    paid seven thousand times (K1 of docs/plans/CONSOLIDATION_SPEC.md). The
    routers are the same in every app, so they are included here once, and
    :func:`create_app` gives each app these same included-router objects.

    An app still owns everything that differs between apps: its state, its
    middleware, its exception handlers and its lifespan. A handler reaches them
    through ``request.app``, which is the app that received the request."""
    site = APIRouter(dependency_overrides_provider=_SiteOverrides)
    browser_dependencies = [Depends(_require_browser_session)]
    site.include_router(web_router, dependencies=browser_dependencies)
    site.include_router(web_issues.router, dependencies=browser_dependencies)
    site.include_router(web_issue_actions.router, dependencies=browser_dependencies)
    site.include_router(web_issue_discussion.router, dependencies=browser_dependencies)
    site.include_router(web_projects.router, dependencies=browser_dependencies)
    site.include_router(web_activity.router, dependencies=browser_dependencies)
    site.include_router(web_boards.router, dependencies=browser_dependencies)
    site.include_router(web_filters.router, dependencies=browser_dependencies)
    site.include_router(web_auth.router, dependencies=browser_dependencies)
    site.include_router(web_mentor.router, dependencies=browser_dependencies)
    site.include_router(web_mentor_graph.router, dependencies=browser_dependencies)
    site.include_router(web_mentor_spaces.router, dependencies=browser_dependencies)
    site.include_router(web_mentor_pages.router, dependencies=browser_dependencies)
    site.include_router(web_labels.router, dependencies=browser_dependencies)
    site.include_router(web_admin.router, dependencies=browser_dependencies)
    site.include_router(web_admin_agents.router, dependencies=browser_dependencies)
    site.include_router(web_admin_security.router, dependencies=browser_dependencies)
    site.include_router(web_admin_automation.router, dependencies=browser_dependencies)
    site.include_router(web_work_context.router, dependencies=browser_dependencies)
    site.include_router(web_palette.router, dependencies=browser_dependencies)
    site.include_router(web_fleet_metrics.router, dependencies=browser_dependencies)

    # Core REST API (users, api tokens, cross-module search).
    site.include_router(users_api.router)
    site.include_router(approvals_api.router)
    site.include_router(workers_api.router)
    site.include_router(fleet_seats_api.router)
    site.include_router(security_api.router)
    site.include_router(mentor_learnings_api.router)
    site.include_router(aegis_dispatch_api.router)
    site.include_router(aegis_embeds_api.router)
    site.include_router(aegis_forge_api.router)
    site.include_router(tokens_api.router)
    site.include_router(idempotency_api.router)
    site.include_router(idempotency_api.admin_router)
    site.include_router(agent_runs_api.router)
    site.include_router(run_controls_api.router)
    site.include_router(answerability_api.router)
    site.include_router(aegis_desk_api.router)
    site.include_router(workflows_playbook_api.router)
    site.include_router(workflows_fleet_assign_api.router)
    # Before search_api: both live under /search, and the workspace route is the
    # more specific path. Registration order does not decide the match here (the
    # paths are distinct), but keeping the composed route adjacent to its layer's
    # other router is what makes the layering legible in one read.
    site.include_router(workflows_workspace_search_api.router)
    site.include_router(search_api.router)
    site.include_router(activity_api.router)
    site.include_router(events_api.router)
    site.include_router(webhooks_api.router)
    site.include_router(attachments_api.router)
    site.include_router(notifications_api.router)

    # Aegis REST API (issues + labels + projects + saved filters).
    site.include_router(aegis_api.router)
    site.include_router(aegis_api.labels_router)
    site.include_router(aegis_api.projects_router)
    site.include_router(aegis_delegations_api.router)
    site.include_router(aegis_filters_api.router)
    site.include_router(aegis_fleet_work_api.router)
    site.include_router(aegis_fleet_attention_api.router)
    site.include_router(aegis_metrics_api.router)
    site.include_router(aegis_notification_priority_api.router)
    site.include_router(aegis_notification_state_api.router)
    site.include_router(aegis_sprints_api.router)
    site.include_router(aegis_automation_api.router)
    site.include_router(aegis_work_context_api.router)
    site.include_router(aegis_fleet_metrics_api.router)

    # Mentor REST API (spaces + pages + versions).
    site.include_router(mentor_api.spaces_router)
    site.include_router(mentor_api.pages_router)
    site.include_router(mentor_api.notebook_router)
    return site


def create_app(
    db_path: str | Path | None = None,
    *,
    network_mode: str | None = None,
    allowed_authorities: tuple[str, ...] | None = None,
    expected_server: tuple[str, int] | None = None,
    loops_after_bind: bool = False,
    max_request_body_bytes: int | None = None,
    token_rate_limit_per_minute: int | None = None,
    anon_rate_limit_per_minute: int | None = None,
    login_rate_limit_per_minute: int | None = None,
    login_account_rate_limit_per_minute: int | None = None,
    idempotency_wait_seconds: float | None = None,
    idempotency_lease_seconds: int | None = None,
    idempotency_ttl_seconds: int | None = None,
    idempotency_max_response_bytes: int | None = None,
) -> FastAPI:
    _configure_logging()
    resolved_db = Path(db_path) if db_path is not None else config.DB_PATH
    resolved_network_mode = (
        config.NETWORK_MODE if network_mode is None else network_mode
    )
    resolved_authorities = deployment.normalize_runtime_authorities(
        config.ALLOWED_AUTHORITIES
        if allowed_authorities is None
        else allowed_authorities,
        network_mode=resolved_network_mode,
    )
    body_limit = (
        config.MAX_REQUEST_BODY_BYTES
        if max_request_body_bytes is None
        else max_request_body_bytes
    )
    token_limit = (
        config.TOKEN_RATE_LIMIT_PER_MINUTE
        if token_rate_limit_per_minute is None
        else token_rate_limit_per_minute
    )
    anon_limit = (
        config.ANON_RATE_LIMIT_PER_MINUTE
        if anon_rate_limit_per_minute is None
        else anon_rate_limit_per_minute
    )
    login_limit = (
        config.LOGIN_RATE_LIMIT_PER_MINUTE
        if login_rate_limit_per_minute is None
        else login_rate_limit_per_minute
    )
    login_account_limit = (
        config.LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE
        if login_account_rate_limit_per_minute is None
        else login_account_rate_limit_per_minute
    )
    idempotency_wait = (
        config.IDEMPOTENCY_WAIT_SECONDS
        if idempotency_wait_seconds is None
        else idempotency_wait_seconds
    )
    idempotency_lease = (
        config.IDEMPOTENCY_LEASE_SECONDS
        if idempotency_lease_seconds is None
        else idempotency_lease_seconds
    )
    idempotency_ttl = (
        config.IDEMPOTENCY_TTL_SECONDS
        if idempotency_ttl_seconds is None
        else idempotency_ttl_seconds
    )
    idempotency_response_limit = (
        config.IDEMPOTENCY_MAX_RESPONSE_BYTES
        if idempotency_max_response_bytes is None
        else idempotency_max_response_bytes
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Startup: bring the schema up to date before serving any request,
        # so the database is always the right shape. Stash the path for handlers.
        conn = db.connect(resolved_db)
        try:
            applied = db.migrate(conn)
        finally:
            conn.close()
        # Log what startup actually did, so an operator watching stdout can see the
        # schema was brought current (or was already so) instead of guessing.
        if applied:
            _logger.info(
                "applied %d migration(s): %s", len(applied), ", ".join(applied)
            )
        else:
            _logger.info("schema already current; no migrations to apply")
        app.state.db_path = resolved_db
        # A process that is the only one serving this database knows that any
        # idempotency key still "executing" has no owner: its process is gone
        # (H14). With another process serving, nothing is assumed.
        serving_lock, alone = background.join_serving(resolved_db)
        if alone and serving_lock is not None:
            conn = db.connect(resolved_db)
            try:
                orphaned = idempotency_commands.orphan_executing(conn)
            finally:
                conn.close()
            background.keep_serving(serving_lock)
            if orphaned:
                _logger.warning(
                    "idempotency: %d key(s) left executing by a process that no "
                    "longer exists now answer idempotency_indeterminate; an admin "
                    "lists them with GET /idempotency-keys/indeterminate",
                    orphaned,
                )
        # Only athena-serve marks its own start; athena-demo pins a listener too.
        _log_cookie_notice(
            launched=config.SERVED_BY_ATHENA_SERVE and expected_server is not None
        )
        # The two background loops: webhook delivery, and the automation rules
        # engine that drains new activity events and fires matching rules. Each
        # setting can turn its loop off (tests do), and a parked subsystem's
        # loop does not run (O3.1). They run in one process per deployment, the
        # one holding the lock beside the database (H13).
        loops = background.Loops(
            resolved_db,
            {
                "webhook delivery": (
                    webhooks.delivery_loop
                    if config.WEBHOOK_DELIVERY_ENABLED
                    and not parked.is_parked("webhooks")
                    else None
                ),
                "automation": (
                    aegis_automation.process_loop
                    if config.AUTOMATION_ENABLED and not parked.is_parked("automation")
                    else None
                ),
                # What blocks agents, pushed to the operator (O4.1), while a
                # topic is configured.
                "operator push": (
                    aegis_operator_push.push_loop if config.NOTIFY_URL else None
                ),
            },
        )
        app.state.background = loops
        # A server that binds a listener starts them itself once it is bound:
        # a start that then fails on the port has run nothing.
        if not loops_after_bind:
            await loops.start()
        # From here the file exists and is this release's: a connection that
        # finds it gone refuses, where SQLite would create an empty one (H16).
        db.begin_serving(resolved_db)
        try:
            yield
        finally:
            db.end_serving(resolved_db)
            # Shutdown: stop the background loops cleanly, then leave the
            # processes serving this database.
            try:
                await loops.stop()
            finally:
                if serving_lock is not None:
                    os.close(serving_lock)

    app = FastAPI(title="Athena", lifespan=lifespan, docs_url=None, redoc_url=None)
    # The footer states which build rendered the page. Not decoration: a
    # long-running process serves old Python under live-reloaded templates
    # (this exact skew broke every htmx button on 2026-08-08), and a visible
    # version that disagrees with the checkout is the ten-second diagnosis.
    # athena.__version__ is the same source guide.py and recovery bundles
    # stamp, so every surface names one version.
    app.state.version = athena_version
    app.state.build_provenance = provenance.CURRENT_BUILD

    # Teach the undo engine each layer's inverses. core/undo.py owns the mechanism
    # and may not import aegis/mentor (the import contract), so the composition
    # root is the only place that may know both — the same reason the routers are
    # assembled here. Registration is idempotent, so building many apps in one
    # process (every test) is fine.
    aegis_issue_undo.register()
    mentor_page_undo.register()
    # The event feed observes, on entry, what the clock made and nobody wrote
    # down: a lapsed lease its caller is accountable for (C4, D11). Same reason
    # as above: core owns the feed and may not import aegis.
    feed_observers.register("lease_lapses", aegis_lease_lapse_commands.observe_lapses)
    # Pausing, revoking or offboarding an account names its active leases and,
    # when the operator asks, releases them through the lease command (C8,
    # D12). Same reason again: core owns those acts and may not import aegis.
    account_leases.register(
        aegis_lease_commands.account_active_leases,
        aegis_lease_commands.release_account_lease,
    )

    # Every JSON refusal carries a registered `code` beside its unchanged
    # `detail` (core/refusal_codes.py owns the codes): the HTTPException and
    # validation handlers, and a JSON 500 for an unhandled exception. The
    # handlers below are registered on narrower types, so they take precedence
    # and name their own codes.
    refusals.install(app)

    # A tagged write that tries to continue ANOTHER actor's run is refused deep
    # in activity.record (transport-neutral, transaction-rolled-back); this maps
    # the refusal to the same 403 shape every authorization failure uses.
    def _run_binding_conflict(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, activity.RunBindingError):
            raise exc
        return JSONResponse(
            status_code=403,
            content={"detail": str(exc), "code": activity.RUN_BINDING_CONFLICT_CODE},
        )

    app.add_exception_handler(activity.RunBindingError, _run_binding_conflict)

    # A scope denial is a probe worth remembering: put it on the trail (its own
    # connection — the request's is dependency-scoped), then answer exactly as
    # the plain 403 always did. Registered on the subclass, so every other
    # HTTPException keeps the shared refusal handling.
    def _record_scope_denial(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, identity.ScopeDenied):
            raise exc
        # Best-effort in full: opening the connection is INSIDE the guard too, so
        # a connect failure can never turn this deliberate 403 into a 500.
        if exc.actor_id is not None:
            try:
                conn = db.connect(request.app.state.db_path)
                try:
                    security_event_commands.record_failure(
                        conn,
                        actor_id=exc.actor_id,
                        verb=security_events.VERB_SCOPE_DENIED,
                        target_kind="user",
                        target_id=exc.actor_id,
                        detail=f"{exc.scope} on {request.method} {request.url.path}",
                    )
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001 — the 403 must go out regardless
                _logger.exception("could not record scope denial")
        return JSONResponse(
            status_code=403,
            content={"detail": exc.detail, "code": exc.code},
            headers=exc.headers,
        )

    app.add_exception_handler(identity.ScopeDenied, _record_scope_denial)

    # A budget refusal is raised inside the metered command's transaction, so that
    # write has already rolled back whole by the time this runs. Recording it here
    # — one app-level owner, its own connection — means every transport (REST, the
    # browser, and MCP through REST) reports the same 429 with the same stable code
    # and Retry-After, and an agent hitting its ceiling always reaches the trail as
    # the decision the operator should see.
    #
    # Once per budget window (F13): the first refusal records the exhaustion and
    # tells the accounts that answer for each issue the refused account holds; a
    # later one records nothing. Every refusal names those leases, so the seat
    # can yield them with reason `capacity`, which is not metered.
    def _coordination_exhausted(
        request: Request, exc: budgets.BudgetExhausted
    ) -> JSONResponse:
        # The coordination counter (D6). The seat cannot comment, claim or
        # delegate until the window ends, and it can still do, complete or
        # yield what it holds, so nobody is told on its behalf: the exhaustion
        # is recorded once per window for the operator, under its own verb.
        try:
            conn = db.connect(request.app.state.db_path)
            try:
                budget_commands.record_exhaustion(
                    conn,
                    actor_id=exc.budget.user_id,
                    counter=budgets.COORDINATION,
                    detail=(
                        f"{exc.budget.coordination_used}/"
                        f"{exc.budget.coordination_limit} coordination writes "
                        f"this {exc.budget.window}; first refused: "
                        f"{request.method} {request.url.path}"
                    ),
                )
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 — the 429 must go out regardless
            _logger.exception("could not record coordination budget exhaustion")
        return JSONResponse(
            status_code=429,
            content={
                "detail": str(exc),
                "code": budgets.COORDINATION_EXHAUSTED_CODE,
                "budget": exc.budget.public(),
                "retry_after_seconds": exc.retry_after_seconds,
            },
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    def _budget_exhausted(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, budgets.BudgetExhausted):
            raise exc
        holder_id = exc.budget.user_id
        if exc.counter == budgets.COORDINATION:
            return _coordination_exhausted(request, exc)
        held: list[dict] = []
        try:
            conn = db.connect(request.app.state.db_path)
            try:
                held = budget_exhaustion_commands.held_leases(conn, holder_id)
                leases_held = "1 lease" if len(held) == 1 else f"{len(held)} leases"
                first = budget_commands.record_exhaustion(
                    conn,
                    actor_id=holder_id,
                    detail=(
                        f"{exc.budget.action_used}/{exc.budget.action_limit} "
                        f"metered actions this {exc.budget.window}; holding "
                        f"{leases_held}; first refused: {request.method} "
                        f"{request.url.path}"
                    ),
                )
                if first is not None:
                    budget_exhaustion_commands.tell_accountable(
                        conn,
                        holder_id=holder_id,
                        retry_after_seconds=exc.retry_after_seconds,
                    )
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 — the 429 must go out regardless
            _logger.exception("could not record budget exhaustion")
        return JSONResponse(
            status_code=429,
            content={
                "detail": str(exc),
                "code": budgets.BUDGET_EXHAUSTED_CODE,
                "budget": exc.budget.public(),
                "held_leases": held,
                "retry_after_seconds": exc.retry_after_seconds,
            },
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    app.add_exception_handler(budgets.BudgetExhausted, _budget_exhausted)

    # A gated action refuses inside the command's transaction, so that write has
    # rolled back whole by the time this runs — which is exactly why the pending
    # request is recorded HERE, on its own connection: a row written inside that
    # transaction would have rolled back with the refusal. Recording is idempotent,
    # so an agent retrying while it waits re-reads its existing ask rather than
    # flooding the operator's queue. 202: the ask was accepted, the action was not.
    # Because the action was not applied, the 202 is marked non-final: it never
    # becomes the Idempotency-Key's receipt, so after the operator decides, the
    # same request under the same key runs again and gets the real outcome.
    def _approval_required(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, approvals.ApprovalRequired):
            raise exc
        mark_response_non_final(request)
        recorded = None
        events_after = None
        try:
            conn = db.connect(request.app.state.db_path)
            try:
                recorded = approval_commands.open_request(
                    conn,
                    actor_id=exc.actor_id,
                    action_kind=exc.action_kind,
                    target_kind=exc.target_kind,
                    target_id=exc.target_id,
                    run_id=run_context.get_run_id(),
                ).public()
                # The cursor the registered `next` waits from (F11): the newest
                # event on the target the requester may read, its own request
                # among them, so the wait answers with the decision, not history.
                newest = activity.list_activity(
                    conn,
                    target_kind=exc.target_kind,
                    target_id=exc.target_id,
                    limit=1,
                    actor=users.get_user(conn, exc.actor_id),
                )
                events_after = int(newest[0]["id"]) if newest else 0
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 — the 202 must go out regardless
            _logger.exception("could not record approval request")
        return JSONResponse(
            status_code=202,
            content={
                "detail": str(exc),
                "code": approvals.APPROVAL_REQUIRED_CODE,
                "approval": recorded,
                "events_after": events_after,
            },
        )

    app.add_exception_handler(approvals.ApprovalRequired, _approval_required)

    # A rejection is an ANSWER, not a delay: 409 rather than 202, so an agent stops
    # retrying instead of waiting for a decision that already arrived.
    #
    # A request the operator sent back is answered the same way, once, under its
    # own code (Q3): the agent does what the note asks and makes the call again.
    # That delivery is recorded here, on a freed connection as an ask is, and
    # the 409 is marked non-final so the same Idempotency-Key runs again
    # instead of replaying "sent back" for ever. If recording fails the answer
    # still goes out, and the next attempt delivers it again.
    def _approval_rejected(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, approvals.ApprovalRejected):
            raise exc
        if exc.request.sent_back:
            mark_response_non_final(request)
            try:
                conn = db.connect(request.app.state.db_path)
                try:
                    approval_commands.deliver_sent_back(conn, exc.request)
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001 — the 409 must go out regardless
                _logger.exception("could not record a sent-back approval as read")
        return JSONResponse(
            status_code=409,
            content={
                "detail": str(exc),
                "code": exc.code,
                "approval": exc.request.public(),
            },
        )

    app.add_exception_handler(approvals.ApprovalRejected, _approval_rejected)

    # Undo refusals are raised transport-neutrally from core/undo.py and from the
    # compensators, so one handler answers identically for REST, the browser, and
    # MCP-through-REST. The status code travels on the exception because the
    # reasons genuinely differ (404 invisible, 409 already reversed or nothing
    # left to reverse, 422 not reversible); `code` is the stable contract.
    def _undo_refused(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, undo.UndoRefused):
            raise exc
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc), "code": exc.code},
        )

    app.add_exception_handler(undo.UndoRefused, _undo_refused)
    app.state.token_rate_limiter = rate_limits.FixedWindowRateLimiter(token_limit)
    # Throttles optional-identity REST reads and signed-inbound attempts by
    # direct client IP. It is not a global browser-request ceiling.
    app.state.anon_rate_limiter = rate_limits.FixedWindowRateLimiter(anon_limit)
    # Throttles POST /login by client IP, before the password hash; see web/auth.py.
    app.state.login_rate_limiter = rate_limits.FixedWindowRateLimiter(login_limit)
    # ...and by the SUBMITTED EMAIL, which is the axis credential stuffing cannot
    # spread across: the per-IP limiter above never sees a distributed run converge
    # on one account. Same limiter, different key.
    app.state.login_account_rate_limiter = rate_limits.FixedWindowRateLimiter(
        login_account_limit
    )

    # Middleware is registered inside-out. Among the general request stack,
    # idempotency wraps the routes and run context wraps idempotency. The body
    # cap is added after session middleware below, so oversized requests are
    # bounded before cookie-controlled SQLite work. The deployment boundary is
    # registered last and sits outside this entire stack.
    async def _browser_session_required(
        request: Request, exc: Exception
    ) -> RedirectResponse:
        if not isinstance(exc, _BrowserSessionRequired):
            raise exc
        del request
        return RedirectResponse("/login", status_code=303)

    app.add_exception_handler(_BrowserSessionRequired, _browser_session_required)

    # Registered first, therefore innermost: it sees each refusal as the routes
    # and their handlers answered it, before the idempotency middleware stores
    # the response (F15).
    app.add_middleware(RefusalTraceMiddleware, db_path=resolved_db)
    app.add_middleware(
        IdempotencyMiddleware,
        db_path=resolved_db,
        wait_seconds=idempotency_wait,
        lease_seconds=idempotency_lease,
        ttl_seconds=idempotency_ttl,
        max_response_bytes=idempotency_response_limit,
    )
    app.add_middleware(RunContextMiddleware)

    # A parked subsystem (operator specification O3.1, core/parked.py) keeps its
    # routes registered and answers each with 410 and what to use instead,
    # before any run, idempotency or route work. Inside the session middleware,
    # so a refused page renders inside the shell for whoever is signed in.
    @app.middleware("http")
    async def answer_parked(request: Request, call_next):
        name = parked.route_subsystem(get_route_path(request.scope))
        if name is None:
            return await call_next(request)
        return _parked_response(request, name)

    @app.middleware("http")
    async def attach_session_user(request: Request, call_next):
        # Packaged static assets are identical for everyone and identify nobody, so
        # they skip session resolution entirely. This is not a micro-optimization:
        # the cookie a signed-in browser sends on EVERY asset request was opening a
        # SQLite connection, resolving the session, and — for an admin — building
        # the whole fleet-attention rollup, once per stylesheet and once per script.
        # A page load therefore paid for the rollup several times over, and
        # `private, no-store` (below) guaranteed the browser asked again next time.
        if _path_matches_root(request.url.path, "/static"):
            request.state.user = None
            request.state.csrf_token = None
            request.state.nav = NavCounts(None, None)
            request.state.oidc_enabled = False
            return await call_next(request)
        # Resolve the browser session once per request onto request.state.user,
        # so every page (and the nav) knows who is logged in without each route
        # re-doing it. The session's CSRF token rides alongside on
        # request.state.csrf_token, so forms can embed it and verify_csrf can
        # check it. No cookie → no DB hit; both stay None.
        request.state.user = None
        request.state.csrf_token = None
        # The Intervene nav's counts (unread inbox; the admin-only "needs you"
        # rollup). Nothing when logged out; see below for a session.
        request.state.nav = NavCounts(None, None)
        # Whether SSO is configured, so the nav can show the linked-identities link
        # only when it's relevant. Evaluated per request so tests/config see it live.
        request.state.oidc_enabled = config.oidc_enabled()
        # Machine callbacks authenticate their raw body, not a browser cookie.
        # Ignoring cookies here keeps an attacker-controlled cookie from opening
        # SQLite before the endpoint's HMAC gate.
        signed_inbound = _is_signed_inbound(
            request.method, get_route_path(request.scope)
        )
        raw = None if signed_inbound else request.cookies.get(config.SESSION_COOKIE)
        if raw:
            # The request's one connection (see RequestConnectionMiddleware) rather
            # than a second one opened and thrown away here — resolving a cookie used
            # to cost a full ~2.2 ms attach on top of the route's own.
            conn = deps.request_connection(request).get()
            try:
                request.state.user = sessions.resolve_session(conn, raw)
                # The pause lever reaches browser sessions too: a paused user is
                # treated as signed out (no writes, no personal surfaces) until
                # an admin resumes them — without burning their session.
                if request.state.user is not None and request.state.user.get(
                    "paused_at"
                ):
                    request.state.user = None
                if request.state.user is not None:
                    request.state.csrf_token = sessions.csrf_token_for(conn, raw)
                    # The number that decides whether you need to look must not
                    # live only on the dashboard: the Intervene badge shows the
                    # "needs you" rollup (admins only: it aggregates admin-scoped
                    # reads) and the unread inbox beside it.
                    #
                    # Both are read lazily, on first use and once per request
                    # (web/nav.py). Only a page that renders the nav, or the
                    # attention card's live refresh, ever asks, so a JSON route, a
                    # health check or a 404 carrying an admin cookie pays nothing,
                    # and the dashboard reuses the badge's read for its card (U6).
                    #
                    # There is deliberately NO cache across requests. A cache would
                    # trade staleness in an attention badge — the signal whose whole
                    # job is to be current — for read time that scales with fleet
                    # size, not trail size (the 0075 verb-window index removed the
                    # activity scans). If a large fleet makes the rollup itself
                    # hurt, the fix is in the rollup, measured, not a cache.
                    request.state.nav = NavCounts(conn, request.state.user)
            finally:
                # Not closed here: the route, the idempotency publish and any
                # exception handler still need it. The middleware that opened it
                # closes it once, at the end of the request.
                deps.RequestConnection._ensure_clean(conn)
        return await call_next(request)

    # Outside the session middleware, so the one connection also spans the layers
    # that run AFTER the route returns (the idempotency publish, an exception
    # handler recording a refusal). It opens lazily, so sitting this high costs a
    # request that never reaches the database nothing at all.
    app.add_middleware(RequestConnectionMiddleware)
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=body_limit)

    @app.middleware("http")
    async def harden_http(request: Request, call_next):
        # Minted BEFORE the routes run, because the templates have to embed it, and
        # spent in this response's own CSP below. One per response, unguessable, so
        # injected markup cannot carry a matching one.
        request.state.csp_nonce = secrets.token_urlsafe(16)
        response = await call_next(request)
        _apply_private_cache_policy(request, response)
        return _attach_security_headers(
            response,
            nonce=request.state.csp_nonce,
            is_https=request.url.scheme == "https",
        )

    # A saturated signed-inbound peer is refused before the body cap buffers bytes
    # or browser/session middleware runs.
    app.add_middleware(
        SignedInboundRateLimitMiddleware,
        limiter=app.state.anon_rate_limiter,
    )
    # Inside the deployment boundary, outside everything else: a request refused
    # for an unsupported Host or socket never ran any Athena work, so timing it
    # would report the cost of a rejection as if it were a slow page. Everything
    # past that point — limiter, body cap, session, route, database, idempotency
    # publish — is inside this timer.
    app.add_middleware(
        SlowRequestLogMiddleware,
        threshold_ms=config.SLOW_REQUEST_LOG_MS,
    )
    # Registered last, therefore outermost: unsupported accepted-socket addresses
    # and Host authorities are refused before body, session, limiter, route, or DB
    # work. Empty authorities intentionally make raw unconfigured ASGI startup
    # answer no HTTP requests; athena-serve installs the validated allowlist.
    app.add_middleware(
        DeploymentBoundaryMiddleware,
        network_mode=resolved_network_mode,
        allowed_authorities=resolved_authorities,
        expected_server=expected_server,
    )
    # Outside even the boundary: every request gets an id and one log line,
    # a refused Host included (H15). It does no work but that.
    app.add_middleware(RequestLogMiddleware)

    # Mount web foundation (static + Jinja templates + page router).
    # This is the only place the web layer is wired. Do not change /healthz or lifespan.
    # Resolve package-owned assets from the installed module, not the process cwd.
    # Keeping them inside athena/ makes editable checkouts and built wheels obey the
    # same runtime contract instead of making a wheel reach back into a repo layout.
    package_root = Path(__file__).resolve().parent
    app.mount(
        "/static",
        StaticFiles(directory=package_root / "static"),
        name="static",
    )
    # The templates and the static fingerprint are the package's, the same for
    # every app in the process: see _site_templates.
    templates = _site_templates()
    app.state.static_version = templates.env.globals["static_version"]
    init_templates(templates)
    # Every router, by reference: see _site_router. The app adds only its own
    # few routes below (the documents and the probes).
    app.router.routes.extend(_site_router().routes)
    app.dependency_overrides = _OverridesAreSiteWide()

    # The agent-facing OpenAPI document (agent_openapi.py): the operations an
    # agent's token can call, with the headers and refusal body the middleware
    # and handlers enforce. Registered exactly as FastAPI registers
    # /openapi.json — a plain route, GET and HEAD, no dependency — so it has the
    # same access rule: public product metadata. Built once from the finished
    # app: athena-serve starts the build when its listener is bound (ops.py),
    # any other server on the first request; /openapi.json is left untouched.
    app.state.agent_openapi = AgentDocument(app, AGENT_TRANSPORT)

    def agent_openapi(request: Request) -> JSONResponse:
        return JSONResponse(request.app.state.agent_openapi.get())

    app.add_route(AGENT_OPENAPI_URL, agent_openapi, include_in_schema=False)

    # Framework-generated browser HTML follows the same session-only policy as
    # Athena web routes. The machine-readable OpenAPI document remains public
    # product metadata; it carries no workspace rows or credential facts.
    @app.get(
        "/docs",
        include_in_schema=False,
        dependencies=[Depends(_require_browser_session)],
    )
    def swagger_ui() -> Response:
        return get_swagger_ui_html(
            openapi_url=app.openapi_url or "/openapi.json",
            title=f"{app.title} - Swagger UI",
            oauth2_redirect_url="/docs/oauth2-redirect",
        )

    @app.get(
        "/docs/oauth2-redirect",
        include_in_schema=False,
        dependencies=[Depends(_require_browser_session)],
    )
    def swagger_ui_redirect() -> Response:
        return get_swagger_ui_oauth2_redirect_html()

    @app.get(
        "/redoc",
        include_in_schema=False,
        dependencies=[Depends(_require_browser_session)],
    )
    def redoc() -> Response:
        return get_redoc_html(
            openapi_url=app.openapi_url or "/openapi.json",
            title=f"{app.title} - ReDoc",
        )

    @app.get("/healthz")
    def healthz():
        """Liveness check — cheap, no DB hit. Used by tests and monitoring."""
        return {"status": "ok"}

    @app.get("/version")
    def version(request: Request):
        """Code identity snapshot — public metadata with no database access."""
        return request.app.state.build_provenance.as_dict()

    @app.get("/readyz")
    def readyz(request: Request):
        """Readiness check — verifies the SQLite database is reachable and migrated."""
        try:
            conn = db.connect(request.app.state.db_path)
            try:
                db.migration_status(conn)
            finally:
                conn.close()
        except (OSError, sqlite3.Error, db.MigrationIntegrityError) as exc:
            # The probe's caller is told only that it is unavailable; why goes
            # to the operator's log, once per change of reason (H16).
            refusals.note_database(request.app, f"{type(exc).__name__}: {exc}")
            return JSONResponse(
                {"status": "error", "database": "unavailable", "code": "unavailable"},
                status_code=503,
            )
        refusals.note_database(request.app, None)
        return {
            "status": "ok",
            "database": "ok",
            # Whether this process runs the background loops (H13).
            "background_loops": request.app.state.background.state,
        }

    return app


# Direct Uvicorn startup through this module-global instance is an unsupported
# development escape hatch. athena-serve constructs a fresh app pinned to the
# exact listener it preflighted and hands that object to Uvicorn directly.
app = create_app()
