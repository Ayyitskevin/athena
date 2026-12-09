"""Real lifespan coverage for background-loop startup and shutdown.

The app has one background loop, the operator push, on while a topic is
configured. The lifespan tests put a probe in its place; that every loop is
stopped before one's failure is raised takes two, so that test hands the two
to ``background.Loops`` as the app does.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient

from athena import background, config
from athena.aegis import operator_push
from athena.core import db
from athena.main import create_app


@dataclass
class _LoopProbe:
    cleanup_error: str | None = None
    started: threading.Event = field(default_factory=threading.Event)
    cleaned: threading.Event = field(default_factory=threading.Event)
    task: asyncio.Task[object] | None = None
    connection: sqlite3.Connection | None = None

    async def run(self, db_path: str | Path) -> None:
        task = asyncio.current_task()
        assert task is not None
        self.task = task
        self.connection = db.connect(db_path)
        self.started.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.connection.close()
            # A suspension point makes the assertion prove lifespan awaited the
            # cleanup coroutine, rather than merely requesting cancellation.
            await asyncio.sleep(0)
            self.cleaned.set()
            if self.cleanup_error is not None:
                raise RuntimeError(self.cleanup_error)

    def assert_fully_stopped(self) -> None:
        assert self.cleaned.is_set()
        assert self.task is not None
        assert self.task.done()
        assert self.connection is not None
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            self.connection.execute("SELECT 1")


def _enable_probed_loop(monkeypatch: pytest.MonkeyPatch, probe: _LoopProbe) -> None:
    monkeypatch.setattr(config, "NOTIFY_URL", "https://ntfy.example/ops")
    monkeypatch.setattr(operator_push, "push_loop", probe.run)


def test_lifespan_starts_and_fully_awaits_enabled_background_loops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _LoopProbe()
    _enable_probed_loop(monkeypatch, probe)

    with TestClient(create_app(tmp_path / "athena.db")):
        assert probe.started.wait(timeout=2)
        assert not probe.cleaned.is_set()

    probe.assert_fully_stopped()


def test_lifespan_propagates_a_cleanup_failure_once_the_loop_has_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _LoopProbe(cleanup_error="push cleanup failed")
    _enable_probed_loop(monkeypatch, probe)

    with pytest.raises(RuntimeError, match="push cleanup failed"):
        with TestClient(create_app(tmp_path / "athena.db")):
            assert probe.started.wait(timeout=2)

    probe.assert_fully_stopped()


def test_stop_finishes_every_cleanup_before_propagating_one_failure(
    tmp_path: Path,
) -> None:
    database = tmp_path / "athena.db"
    failing = _LoopProbe(cleanup_error="first cleanup failed")
    other = _LoopProbe()

    async def run() -> None:
        loops = background.Loops(database, {"first": failing.run, "second": other.run})
        await loops.start()
        assert loops.state == background.RUNNING
        # One turn of the event loop takes each loop to where it waits.
        await asyncio.sleep(0)
        assert failing.started.is_set() and other.started.is_set()
        assert not failing.cleaned.is_set()
        assert not other.cleaned.is_set()
        with pytest.raises(RuntimeError, match="first cleanup failed"):
            await loops.stop()

    asyncio.run(run())

    failing.assert_fully_stopped()
    other.assert_fully_stopped()
