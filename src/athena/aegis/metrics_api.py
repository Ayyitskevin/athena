"""``GET /metrics``: what needs the operator, for Prometheus (operator
specification O4.2).

The attention card's counts, in the OpenMetrics text format, for an operator
whose alerting lives in Prometheus and Grafana: one gauge per signal, the
"needs you" sum, which subsystems are parked, and the build. A scraper
presents ``ATHENA_METRICS_TOKEN``, a secret that reads this route and nothing
else; an administrator's token reads it too. It writes nothing.
"""

from __future__ import annotations

import hmac
import sqlite3

from fastapi import APIRouter, Depends, Header, Request, Response

from athena import __version__ as athena_version
from athena import config
from athena.aegis import fleet_attention
from athena.core import identity, parked
from athena.core.deps import get_conn

router = APIRouter(tags=["aegis"])

CONTENT_TYPE = "application/openmetrics-text; version=1.0.0; charset=utf-8"
_BEARER = "bearer "


def scraper(authorization: str | None) -> bool:
    """Whether the request presents the configured metrics token."""
    token = config.METRICS_TOKEN
    if not token or authorization is None:
        return False
    if not authorization.lower().startswith(_BEARER):
        return False
    presented = authorization[len(_BEARER) :].strip()
    return hmac.compare_digest(presented.encode(), token.encode())


def render(conn: sqlite3.Connection) -> str:
    """The exposition: every family typed and described, then ``# EOF``."""
    card = fleet_attention.build_attention(conn)
    lines = [
        "# TYPE athena_attention gauge",
        "# HELP athena_attention What needs the operator, by fleet-attention signal.",
        *(
            f'athena_attention{{signal="{signal["key"]}"}} {signal["count"]}'
            for signal in card["signals"]
        ),
        "# TYPE athena_needs_you gauge",
        "# HELP athena_needs_you The sum of every signal: the cockpit's needs-you figure.",
        f"athena_needs_you {card['total']}",
        "# TYPE athena_parked gauge",
        "# HELP athena_parked 1 for a subsystem parked on this Athena, 0 for one served.",
        *(
            f'athena_parked{{subsystem="{name}"}} {int(parked.is_parked(name))}'
            for name in parked.SUBSYSTEMS
        ),
        "# TYPE athena_build info",
        "# HELP athena_build The build this process runs.",
        f'athena_build_info{{version="{athena_version}"}} 1',
        "# EOF",
    ]
    return "\n".join(lines) + "\n"


def _metrics_reader(
    request: Request,
    authorization: str | None = Header(default=None),
    x_athena_actor: str | None = Header(default=None, alias=identity.ACTOR_HEADER),
    conn: sqlite3.Connection = Depends(get_conn),
) -> None:
    """The route's identity boundary: the metrics token, which names no
    account, or an administrator resolved as every other route resolves one."""
    if not scraper(authorization):
        identity.require_admin(
            identity.current_actor(request, authorization, x_athena_actor, conn)
        )


@router.get(
    "/metrics", include_in_schema=False, dependencies=[Depends(_metrics_reader)]
)
def metrics(conn: sqlite3.Connection = Depends(get_conn)) -> Response:
    """The counts, for the metrics token or an administrator."""
    return Response(render(conn), media_type=CONTENT_TYPE)
