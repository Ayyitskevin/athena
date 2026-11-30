"""Subsystems that are parked (operator specification O3.1, D70).

Athena is for agents, and an operator of agent fleets judged five subsystems
as ones no agent reaches for. They are parked, not cut: their routes stay
registered and answer 410 with what to use instead, their MCP tools leave
every listing, their background loops do not run, and the cockpit stops
linking to them. Code and tables stay for one review cycle, so unparking is
one setting: ``ATHENA_UNPARK`` names the subsystems to serve again (or
``all``). A parked subsystem still unwanted at the next review is cut.

This module is the one list of what is parked: the HTTP middleware, the MCP
server, the background loops and the templates all ask it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re
from types import MappingProxyType

from athena import config


@dataclass(frozen=True, slots=True)
class Parked:
    """One parked subsystem: its routes, its MCP tools, and what to use."""

    name: str
    why: str
    instead: str
    # Route paths, FastAPI style (``{id}`` is one segment); a trailing ``/*``
    # also matches everything beneath the path.
    routes: tuple[str, ...]
    tools: tuple[str, ...] = ()


SUBSYSTEMS: Mapping[str, Parked] = MappingProxyType(
    {
        parked.name: parked
        for parked in (
            Parked(
                "automation",
                why="admin-only rules no agent profile reaches, and the only writes "
                "that skip approval gates and budgets",
                instead="have an agent or a scheduled job make the change through "
                "the API, where approvals and budgets apply",
                routes=("/automation/*", "/admin/automation/*"),
                tools=(
                    "create_automation_rule",
                    "delete_automation_rule",
                    "get_automation_rule",
                    "list_automation_failures",
                    "list_automation_rules",
                    "set_automation_rule_enabled",
                ),
            ),
            Parked(
                "webhooks",
                why="outbound subscriptions post one generic event per request, "
                "which no chat tool takes without a relay",
                instead="read GET /events with a cursor (wait_for_events over MCP): "
                "it resumes where it stopped and respects visibility",
                routes=("/webhooks/*", "/admin/webhooks/*"),
            ),
            Parked(
                "graph",
                why="the graph answers coordinates for a picture and the mention "
                "finder a browser panel; neither is an agent's question",
                instead="read backlinks and outgoing links: GET /issues/{id}/backlinks, "
                "/pages/{id}/backlinks and /pages/{id}/outgoing-links; a work "
                "context carries both",
                routes=(
                    "/issues/{id}/graph",
                    "/pages/{id}/graph",
                    "/aegis/issues/{id}/graph",
                    "/mentor/pages/{id}/graph",
                    "/issues/{id}/related",
                    "/pages/{id}/related",
                    "/issues/{id}/unlinked-mentions",
                    "/pages/{id}/unlinked-mentions",
                    "/issues/{id}/link-mention",
                    "/pages/{id}/link-mention",
                    "/aegis/issues/{id}/link-mention",
                    "/mentor/pages/{id}/link-mention",
                ),
                tools=(
                    "link_graph",
                    "related_items",
                    "unlinked_mentions",
                    "link_mention",
                ),
            ),
            Parked(
                "saved_filters",
                why="agents query with search_work and count_work, and a person "
                "bookmarks the issue list's address",
                instead="bookmark /aegis/issues with its query, or call search_work",
                routes=("/filters/*", "/aegis/filters/*"),
            ),
            Parked(
                "sprints",
                why="time-boxes are a human ritual; agents pull work from the "
                "ready queue",
                instead="issues keep their sprint and the sprint: query term; plan "
                "with priorities and the ready queue",
                routes=(
                    "/sprints/*",
                    "/projects/{id}/sprints",
                    "/aegis/projects/{id}/sprints",
                    "/aegis/sprints/*",
                    "/projects/{id}/timeline",
                    "/aegis/projects/{id}/timeline",
                    "/issues/{id}/sprint",
                    "/aegis/issues/{id}/sprint",
                ),
                tools=(
                    "complete_sprint",
                    "create_sprint",
                    "delete_sprint",
                    "get_sprint",
                    "list_sprints",
                    "start_sprint",
                    "update_sprint",
                    "set_issue_sprint",
                    "project_timeline",
                ),
            ),
        )
    }
)


def _pattern(route: str) -> re.Pattern[str]:
    below = route.endswith("/*")
    body = re.escape(route.removesuffix("/*")).replace(r"\{id\}", r"[^/]+")
    return re.compile(f"^{body}(?:/.*)?$" if below else f"^{body}/?$")


_ROUTES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (_pattern(route), parked.name)
    for parked in SUBSYSTEMS.values()
    for route in parked.routes
)
_TOOLS: Mapping[str, str] = MappingProxyType(
    {tool: parked.name for parked in SUBSYSTEMS.values() for tool in parked.tools}
)


def unparked() -> frozenset[str]:
    """The subsystems ``ATHENA_UNPARK`` serves again, read at call time so a
    test (or a reloaded setting) sees it live. ``all`` serves every one; an
    unknown name is ignored rather than refused, so a typo parks, never serves
    more."""
    named = {part.strip() for part in config.UNPARK.split(",") if part.strip()}
    if "all" in named:
        return frozenset(SUBSYSTEMS)
    return frozenset(named & set(SUBSYSTEMS))


def parked_now() -> tuple[str, ...]:
    """The subsystems parked on this Athena now, in a fixed order: what
    ``GET /me`` reports, so an MCP server leaves out the same tools."""
    serving = unparked()
    return tuple(name for name in SUBSYSTEMS if name not in serving)


def is_parked(name: str) -> bool:
    if name not in SUBSYSTEMS:
        raise KeyError(f"{name!r} is not a parked subsystem")
    return name not in unparked()


def route_subsystem(path: str) -> str | None:
    """The parked subsystem a request path belongs to, or None. Unparked
    subsystems answer None, so their routes serve as before."""
    serving = unparked()
    for pattern, name in _ROUTES:
        if name not in serving and pattern.match(path):
            return name
    return None


def tool_subsystem(tool: str) -> str | None:
    """The subsystem an MCP tool belongs to, parked or not, or None."""
    return _TOOLS.get(tool)


def tools_of(names: Iterable[str]) -> frozenset[str]:
    """The MCP tools of the named subsystems. A name this build does not know
    (a newer server's) carries no tools here."""
    return frozenset(
        tool for name in names if name in SUBSYSTEMS for tool in SUBSYSTEMS[name].tools
    )


def refusal(name: str) -> dict[str, str]:
    """The body a parked route answers with (410, code ``parked``)."""
    parked = SUBSYSTEMS[name]
    return {
        "detail": (
            f"{name.replace('_', ' ')} is parked on this Athena: {parked.why}. "
            f"Instead, {parked.instead}. ATHENA_UNPARK={name} serves it again."
        ),
        "code": "parked",
        "parked": name,
        "instead": parked.instead,
    }
