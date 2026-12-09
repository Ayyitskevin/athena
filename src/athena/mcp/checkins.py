"""The session checks its own run in (Q8.1 of docs/plans/archive/CONVERSATION_SPEC.md).

A check-in says a run's process is alive. It was the agent's to send
(``heartbeat_agent_run``), and in a mock run of three fresh agents none sent
one: nothing they read told them to, and a model in the middle of editing files
does not stop to call a tool every minute. After ``ATHENA_AGENT_RUN_STALE_SECONDS``
(90) each of their claims read "missed its check-in" on the operator's card,
so the card flagged every agent that was simply working.

``athena-mcp`` is the process the check-in is about: it lives exactly as long
as the client session that started it. So it sends the check-in itself, on a
timer, once the session has written under its run. A session that dies stops
checking in, and its claim is flagged within the threshold instead of at the
lease's end, which is what the signal is for.

It reports that the session is alive, nothing more. Whether work is moving is
the lease's and the progress lane's question, as before.
"""

from __future__ import annotations

from collections.abc import Mapping
import threading
from typing import Any

from athena.mcp.client import AthenaError

ENV = "ATHENA_MCP_CHECKIN_SECONDS"
#: Half the default stale threshold: one missed beat is not yet "stale".
DEFAULT_SECONDS = 45.0
#: Answers that will not change while this session lives: stop asking.
_FINAL_STATUSES = frozenset({401, 403})


def interval_from_env(environ: Mapping[str, str]) -> float:
    """Seconds between check-ins: ``ATHENA_MCP_CHECKIN_SECONDS``, 45 when
    unset, ``0`` to send none. Anything else that is not a number of seconds
    is a ``ValueError`` naming the variable, so a typo stops the server
    instead of silently turning the check-ins off."""
    raw = (environ.get(ENV) or "").strip()
    if not raw:
        return DEFAULT_SECONDS
    try:
        seconds = float(raw)
    except ValueError:
        seconds = -1.0
    if seconds < 0 or seconds != seconds or seconds == float("inf"):
        raise ValueError(
            f"{ENV} must be a number of seconds, or 0 to send no check-ins; got {raw!r}"
        )
    return seconds


class SessionCheckins:
    """Check this session's run in every ``interval`` seconds while it lives.

    Nothing is sent before the session's first write: a session that only
    reads has no run to speak of, and a check-in must not be what first names
    one. Nothing is sent for an account that is not an agent (a check-in is an
    agent's; the account is read once, with ``whoami``, so no refusal is ever
    recorded against a person). A 401 or 403 ends the check-ins for good; any
    other failure is tried again at the next beat. Nothing here raises: a
    session never fails because its liveness report did."""

    def __init__(self, client: Any, *, interval: float) -> None:
        self._client = client
        self.interval = interval
        self.sent = 0
        self._is_agent: bool | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.interval <= 0 or self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="athena-mcp-checkins", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def beat(self) -> bool:
        """Send one check-in if this session should; False ends them for good."""
        if not getattr(self._client, "writes", 0):
            return True
        try:
            if self._is_agent is None:
                self._is_agent = bool(self._client.whoami().get("is_agent"))
            if not self._is_agent:
                return False
            self._client.heartbeat_agent_run()
        except AthenaError as exc:
            return exc.status_code not in _FINAL_STATUSES
        except Exception:  # noqa: BLE001 — a liveness report must never raise
            return True
        self.sent += 1
        return True

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            if not self.beat():
                return
