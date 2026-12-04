"""Application command for cooperative agent-run heartbeats."""

from __future__ import annotations

import sqlite3
from typing import Any, Literal

from athena import config
from athena.core import (
    activity,
    agent_run_checkins,
    db,
    reported_usage,
    run_context,
    tokens,
)

ErrorKind = Literal[
    "unauthorized",
    "forbidden",
    "invalid",
    "run_id_mismatch",
    "run_header_invalid",
    "capacity",
]


class AgentRunCommandError(Exception):
    """A transport-neutral heartbeat rejection."""

    def __init__(
        self, kind: ErrorKind, detail: str, *, extra: dict[str, Any] | None = None
    ):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail
        # Structured fields beside the prose: the bound a capacity refusal names.
        self.extra = extra


_WRITE_SCOPES = frozenset(
    {tokens.ISSUE_WRITE_SCOPE, tokens.DOCS_WRITE_SCOPE, tokens.ADMIN_SCOPE}
)


def _session_run_id() -> str | None:
    """The run this request is tagged with, in the strict form a check-in keys
    on, or None when the request carries none.

    The request path is forgiving: it drops a run header in a server-reserved
    namespace, cuts one over 200 characters short and keeps one the strict form
    rejects (A12). A heartbeat keys state on the session's run, so a header that
    was sent but would not be recorded exactly as sent is refused here,
    ``run_header_invalid``, never read as absent or as some other run."""
    header = run_context.get_client_run_header()
    if header is None:
        # No client header: an in-process caller's run context, if any.
        raw = run_context.get_run_id()
        if raw is None:
            return None
        try:
            return run_context.strict_run_id(raw)
        except ValueError as exc:
            raise AgentRunCommandError("invalid", str(exc)) from exc
    if run_context.is_reserved_run_id(header.strip()):
        raise AgentRunCommandError(
            "run_header_invalid",
            "X-Athena-Run names a server-reserved run namespace "
            f"({', '.join(run_context.RESERVED_RUN_ID_PREFIXES)}), which a client "
            "may not stamp, so the request carries no run; send a run of your own",
        )
    try:
        strict = run_context.strict_run_id(header)
    except ValueError as exc:
        raise AgentRunCommandError(
            "run_header_invalid",
            f"X-Athena-Run is not a valid run id ({exc}), so this request's run "
            "is not the one sent; send a valid run id in the header",
        ) from exc
    if strict != run_context.get_run_id():
        raise AgentRunCommandError(
            "run_header_invalid",
            "X-Athena-Run would be recorded differently from how it was sent "
            "(cut short or reshaped); send it in its canonical form",
        )
    return strict


def heartbeat(
    conn: sqlite3.Connection,
    *,
    actor: dict | None,
    run_id: object = None,
    usage: object = None,
) -> dict:
    """Create or refresh this bearer-authenticated agent's run check-in.

    Authentication metadata is accepted only from ``current_actor``: a caller without
    ``_token_id`` is a browser/session or trusted-header actor and is refused. The
    command repeats policy checks below the transport, then serializes the upsert with
    SQLite's writer reservation so concurrent first heartbeats converge on one row.

    The run reported is the session's (A12): the run this request is tagged with
    (``run_context``, set from ``X-Athena-Run``, which athena-mcp sends with its
    client's run id). An omitted ``run_id`` means that run; a ``run_id`` that is
    not it is refused ``run_id_mismatch``. With no session run, ``run_id`` is
    required, as before.
    """
    if actor is None:
        raise AgentRunCommandError("unauthorized", "authentication required")

    token_id = actor.get("_token_id")
    if isinstance(token_id, bool) or not isinstance(token_id, int) or token_id < 1:
        raise AgentRunCommandError("forbidden", "bearer token required")
    if not actor.get("is_agent"):
        raise AgentRunCommandError("forbidden", "agent account required")

    scopes = actor.get("_token_scopes")
    if scopes is None or not _WRITE_SCOPES.intersection(scopes):
        raise AgentRunCommandError("forbidden", "token scope required: a write scope")

    session_run_id = _session_run_id()
    if run_id is None:
        if session_run_id is None:
            raise AgentRunCommandError(
                "invalid",
                "run_id is required: send run_id, or tag the request with X-Athena-Run",
            )
        run_id = session_run_id
    try:
        normalized_run_id = run_context.strict_run_id(run_id)
    except ValueError as exc:
        raise AgentRunCommandError("invalid", str(exc)) from exc
    if session_run_id is not None and normalized_run_id != session_run_id:
        raise AgentRunCommandError(
            "run_id_mismatch",
            f"run_id {normalized_run_id!r} is not this session's run "
            f"{session_run_id!r}; omit run_id to report on the session's run",
        )

    reported: dict | None = None
    if usage is not None:
        # Validated before the writer transaction: a refused report must not even
        # refresh the check-in. Credential refusal is write-path only.
        try:
            reported = reported_usage.normalize_usage(usage)
            reported_usage.refuse_credentials(reported)
        except ValueError as exc:
            raise AgentRunCommandError("invalid", str(exc)) from exc

    agent_id = actor.get("id")
    if isinstance(agent_id, bool) or not isinstance(agent_id, int) or agent_id < 1:
        raise AgentRunCommandError("forbidden", "agent account required")

    with db.transaction(conn, immediate=True):
        # Re-resolve both security facts under the same writer transaction as the
        # check-in. A fabricated/stale actor dict cannot bind another user's token or
        # keep reporting after the user is unmarked as an agent.
        owner = conn.execute(
            "SELECT 1 FROM users WHERE id = ? AND is_agent = 1", (agent_id,)
        ).fetchone()
        token = conn.execute(
            "SELECT scopes FROM api_tokens WHERE id = ? AND user_id = ? "
            "AND revoked_at IS NULL",
            (token_id, agent_id),
        ).fetchone()
        if owner is None:
            raise AgentRunCommandError("forbidden", "agent account required")
        if token is None:
            raise AgentRunCommandError("forbidden", "live bearer token required")
        try:
            live_scopes = tokens.parse_scopes(token["scopes"])
        except ValueError as exc:
            raise AgentRunCommandError(
                "forbidden", "token scope required: a write scope"
            ) from exc
        if not _WRITE_SCOPES.intersection(live_scopes):
            raise AgentRunCommandError(
                "forbidden", "token scope required: a write scope"
            )
        existing = conn.execute(
            "SELECT 1 FROM agent_run_checkins WHERE agent_id = ? AND run_id = ?",
            (agent_id, normalized_run_id),
        ).fetchone()
        if existing is None:
            row_count = conn.execute(
                "SELECT COUNT(*) AS n FROM agent_run_checkins WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()["n"]
            limit = config.AGENT_RUN_MAX_CHECKINS_PER_AGENT
            # At the ceiling a new run makes room (D94): the oldest reports of
            # runs that hold no live lease go, in this transaction. Only rows
            # of lease-holding runs are kept at any cost, so a refusal means
            # every row the new one would displace is such a run's.
            if row_count >= limit and (
                agent_run_checkins.evict_unleased(
                    conn, agent_id=agent_id, count=row_count - limit + 1
                )
                is None
            ):
                raise AgentRunCommandError(
                    "capacity",
                    "agent run check-in capacity reached, and too few "
                    "check-ins of runs without a live lease remain to make "
                    "room; refresh an existing run_id",
                    extra={"limit": limit},
                )
        agent_run_checkins.upsert_checkin(
            conn, agent_id=agent_id, run_id=normalized_run_id, token_id=token_id
        )
        if reported is not None:
            # A reported fact, stored in the event detail: no column, no enforcement.
            activity.record(
                conn,
                actor_id=agent_id,
                verb=reported_usage.VERB_USAGE_REPORTED,
                target_kind="user",
                target_id=agent_id,
                detail=reported_usage.event_detail(normalized_run_id, reported),
                commit=False,
            )

    result = agent_run_checkins.get_checkin(
        conn, agent_id=agent_id, run_id=normalized_run_id
    )
    if result is None:  # defensive: the transaction just made this row durable
        raise RuntimeError("agent run check-in disappeared after commit")
    return result
