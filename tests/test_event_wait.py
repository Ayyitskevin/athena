"""A bounded long-poll on the events feed: `GET /events?after=N&wait=S`.

Why these tests exist: seats drain the trail in sleep loops. A wait lets a consumer
park one request instead, but only if waiting costs the server nothing it cannot
afford: no worker thread, no open transaction, no lock, a hard cap on how many may
wait and for how long, and a visibility rule identical to the immediate read, so a
waiter can never learn, even by timing, that an event it may not read has landed.
When the cap is hit the answer is today's immediate answer, labelled, never an error.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from mcp.server.fastmcp.exceptions import ToolError
from support import bearer, onboard_agent

from athena.core import activity, db, event_wait
from athena.main import SlowRequestLogMiddleware, create_app
from athena.mcp.client import AthenaClient
from athena.mcp.server import build_server

ADMIN = {"X-Athena-Actor": "1"}


# --- the waiting primitive, driven with a fake clock --------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _poller(answers: list[list[dict]]):
    calls = {"n": 0}

    async def poll() -> list[dict]:
        calls["n"] += 1
        return answers.pop(0) if answers else []

    return poll, calls


async def _never_disconnected() -> bool:
    return False


def test_slots_count_and_refuse_past_capacity():
    slots = event_wait.WaiterSlots(2)
    assert slots.capacity == 2 and slots.active == 0
    assert slots.try_acquire() and slots.try_acquire()
    assert not slots.try_acquire()
    assert slots.active == 2
    slots.release()
    assert slots.active == 1 and slots.try_acquire()
    slots.release()
    slots.release()
    assert slots.active == 0


def test_wait_returns_on_the_first_visible_batch_and_releases_its_slot():
    clock = _Clock()
    poll, calls = _poller([[], [], [{"id": 7}]])
    slots = event_wait.WaiterSlots(1)
    rows, outcome, elapsed = asyncio.run(
        event_wait.wait_for_events(
            poll,
            timeout=10,
            slots=slots,
            interval=0.5,
            is_disconnected=_never_disconnected,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    assert rows == [{"id": 7}] and outcome == "event"
    assert calls["n"] == 3 and clock.sleeps == [0.5, 0.5]
    assert elapsed == pytest.approx(1.0)
    assert slots.active == 0


def test_wait_times_out_empty_and_never_sleeps_past_the_deadline():
    clock = _Clock()
    poll, calls = _poller([])
    slots = event_wait.WaiterSlots(1)
    rows, outcome, elapsed = asyncio.run(
        event_wait.wait_for_events(
            poll,
            timeout=1.2,
            slots=slots,
            interval=0.5,
            is_disconnected=_never_disconnected,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    assert rows == [] and outcome == "timeout"
    assert clock.sleeps == [0.5, 0.5, pytest.approx(0.2)]
    assert elapsed == pytest.approx(1.2) and calls["n"] == 4
    assert slots.active == 0


def test_no_free_slot_degrades_to_one_immediate_poll():
    clock = _Clock()
    poll, calls = _poller([[]])
    slots = event_wait.WaiterSlots(1)
    assert slots.try_acquire()  # someone else is waiting
    rows, outcome, elapsed = asyncio.run(
        event_wait.wait_for_events(
            poll,
            timeout=10,
            slots=slots,
            interval=0.5,
            is_disconnected=_never_disconnected,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    assert rows == [] and outcome == "capacity" and elapsed == 0
    assert calls["n"] == 1 and clock.sleeps == []
    assert slots.active == 1  # the other waiter's slot, untouched


def test_a_client_that_went_away_frees_its_slot_without_waiting_out_the_clock():
    clock = _Clock()
    poll, calls = _poller([])
    slots = event_wait.WaiterSlots(1)
    seen = {"n": 0}

    async def gone_after_first_tick() -> bool:
        seen["n"] += 1
        return seen["n"] >= 2

    rows, outcome, _ = asyncio.run(
        event_wait.wait_for_events(
            poll,
            timeout=10,
            slots=slots,
            interval=0.5,
            is_disconnected=gone_after_first_tick,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    assert rows == [] and outcome == "disconnected"
    assert calls["n"] == 2 and slots.active == 0


def test_a_failing_poll_releases_the_slot_and_raises():
    clock = _Clock()
    slots = event_wait.WaiterSlots(1)

    async def broken() -> list[dict]:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        asyncio.run(
            event_wait.wait_for_events(
                broken,
                timeout=1,
                slots=slots,
                interval=0.5,
                is_disconnected=_never_disconnected,
                clock=clock,
                sleep=clock.sleep,
            )
        )
    assert slots.active == 0


# --- something asked of the waiter itself ends its wait (recovery R2.3) --------------


def test_a_wait_ends_when_its_waiter_is_asked_something():
    clock = _Clock()
    poll, calls = _poller([])
    slots = event_wait.WaiterSlots(1)
    looked = {"n": 0}

    async def asked_on_the_third_look() -> bool:
        looked["n"] += 1
        return looked["n"] >= 3

    rows, outcome, elapsed = asyncio.run(
        event_wait.wait_for_events(
            poll,
            timeout=10,
            slots=slots,
            interval=0.5,
            is_disconnected=_never_disconnected,
            asked=asked_on_the_third_look,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    assert rows == [] and outcome == "asked"
    assert elapsed == pytest.approx(1.0) and calls["n"] == 3
    assert slots.active == 0


def test_a_batch_that_landed_is_an_event_whatever_else_is_asked():
    clock = _Clock()
    poll, _ = _poller([[{"id": 9}]])
    looked = {"n": 0}

    async def asked() -> bool:
        looked["n"] += 1
        return True

    rows, outcome, _ = asyncio.run(
        event_wait.wait_for_events(
            poll,
            timeout=10,
            slots=event_wait.WaiterSlots(1),
            interval=0.5,
            is_disconnected=_never_disconnected,
            asked=asked,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    assert rows == [{"id": 9}] and outcome == "event"
    assert looked["n"] == 0  # the batch answered first; nothing else was read


# --- the route, over the real app, with a second connection writing -----------------


@pytest.fixture
def feed(tmp_path, monkeypatch):
    # Poll fast so the tests measure behaviour, not the production interval.
    monkeypatch.setattr(event_wait, "EVENT_WAIT_POLL_SECONDS", 0.05)
    monkeypatch.setattr(event_wait, "SLOTS", event_wait.WaiterSlots(4))
    database = tmp_path / "wait.db"
    with TestClient(create_app(database)) as client:
        admin = client.post(
            "/users",
            json={
                "email": "operator@example.test",
                "name": "Operator",
                "password": "fixture-only-password",
            },
        )
        assert admin.status_code == 201, admin.text
        agent = client.post(
            "/users/onboard_agent",
            json={"email": "reader@example.test", "name": "Reader", "scopes": ["read"]},
            headers=ADMIN,
        )
        assert agent.status_code == 201, agent.text
        public = client.post("/issues", json={"title": "Public"}, headers=ADMIN)
        assert public.status_code == 201, public.text
        project = client.post(
            "/projects", json={"name": "Private", "key": "PRV"}, headers=ADMIN
        )
        assert project.status_code == 201, project.text
        hidden = client.post(
            "/issues",
            json={"title": "Hidden", "project_id": project.json()["id"]},
            headers=ADMIN,
        )
        assert hidden.status_code == 201, hidden.text
        private = client.put(
            f"/projects/{project.json()['id']}/visibility",
            json={"visibility": "private"},
            headers=ADMIN,
        )
        assert private.status_code == 200, private.text
        writer = db.connect(database)  # a second connection: the "other" writer
        baseline = writer.execute("SELECT max(id) FROM activity").fetchone()[0]
        token = agent.json()["token"]["token"]
        try:
            yield {
                "client": client,
                "writer": writer,
                "baseline": baseline,
                "agent_headers": {"Authorization": "Bearer " + token},
                "agent_id": agent.json()["user"]["id"],
                "public_issue": public.json()["id"],
                "hidden_issue": hidden.json()["id"],
            }
        finally:
            writer.close()
    assert event_wait.SLOTS.active == 0  # nothing leaked past the requests


@pytest.fixture
def parked(monkeypatch) -> threading.Event:
    """Set once a waiter has polled, found nothing, and gone to sleep: it is parked.

    The route's own wait runs unchanged; only its sleep is wrapped, so a test can
    wait for the moment a waiter is parked instead of guessing at it with the clock.
    """
    signal = threading.Event()
    real_wait = event_wait.wait_for_events

    async def sleep_parked(seconds: float) -> None:
        signal.set()
        await asyncio.sleep(seconds)

    async def wait_for_events(poll, **options):
        return await real_wait(poll, **options, sleep=sleep_parked)

    monkeypatch.setattr(event_wait, "wait_for_events", wait_for_events)
    return signal


def _until_parked(parked: threading.Event) -> None:
    assert parked.wait(timeout=5), (
        "the waiter never parked: GET /events?wait= did not poll and go to sleep "
        "within 5 s"
    )


def _get_in_thread(
    client: TestClient, url: str, headers: dict
) -> tuple[threading.Thread, list]:
    box: list = []

    def run() -> None:
        started = time.monotonic()
        response = client.get(url, headers=headers)
        box.append((response, time.monotonic() - started))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, box


def test_wait_zero_is_todays_answer(feed):
    client, baseline = feed["client"], feed["baseline"]
    plain = client.get(f"/events?after={baseline}", headers=ADMIN)
    zero = client.get(f"/events?after={baseline}&wait=0", headers=ADMIN)
    assert plain.status_code == 200 and zero.status_code == 200
    assert plain.json() == zero.json()
    assert set(zero.json()) == {"events", "next_after", "has_more"}  # no wait key
    assert zero.json()["events"] == [] and zero.json()["next_after"] == baseline


def test_wait_above_the_cap_is_refused_like_any_other_bound(feed):
    client, baseline = feed["client"], feed["baseline"]
    too_long = client.get(
        f"/events?after={baseline}&wait={event_wait.EVENT_WAIT_MAX_SECONDS + 1}",
        headers=ADMIN,
    )
    assert too_long.status_code == 422


def test_a_waiter_wakes_for_a_visible_event_written_by_another_connection(feed, parked):
    client, baseline = feed["client"], feed["baseline"]
    thread, box = _get_in_thread(client, f"/events?after={baseline}&wait=5", ADMIN)
    _until_parked(parked)
    assert not box  # still parked
    event_id = activity.record(
        feed["writer"],
        actor_id=1,
        verb="noted",
        target_kind="issue",
        target_id=feed["public_issue"],
        commit=True,
    )["id"]
    thread.join(timeout=5)
    assert box, "the waiter never returned"
    response, took = box[0]
    assert response.status_code == 200, response.text
    body = response.json()
    assert [event["id"] for event in body["events"]] == [event_id]
    assert body["next_after"] == event_id and body["has_more"] is False
    assert body["wait"]["outcome"] == "event"
    assert body["wait"]["requested_seconds"] == 5
    assert 0 < body["wait"]["elapsed_seconds"] < 2 and took < 2


def test_a_waiter_does_not_wake_for_an_event_it_may_not_see(feed, parked):
    client, baseline = feed["client"], feed["baseline"]
    agent_headers = feed["agent_headers"]
    thread, box = _get_in_thread(
        client, f"/events?after={baseline}&wait=1", agent_headers
    )
    _until_parked(parked)
    hidden_event = activity.record(
        feed["writer"],
        actor_id=1,
        verb="noted",
        target_kind="issue",
        target_id=feed["hidden_issue"],
        commit=True,
    )["id"]
    thread.join(timeout=5)
    assert box, "the waiter never returned"
    response, took = box[0]
    body = response.json()
    assert body["events"] == [] and body["next_after"] == baseline
    assert body["wait"]["outcome"] == "timeout"
    assert body["wait"]["elapsed_seconds"] >= 1 and took >= 1
    # Positive control: the same event does wake a waiter allowed to see it.
    control = client.get(f"/events?after={baseline}&wait=2", headers=ADMIN).json()
    assert [event["id"] for event in control["events"]] == [hidden_event]
    assert control["wait"]["outcome"] == "event"


def test_past_the_waiter_cap_the_answer_is_immediate_and_labelled(
    feed, parked, monkeypatch
):
    client, baseline = feed["client"], feed["baseline"]
    monkeypatch.setattr(event_wait, "SLOTS", event_wait.WaiterSlots(1))
    waiter, waiter_box = _get_in_thread(
        client, f"/events?after={baseline}&wait=5", ADMIN
    )
    _until_parked(parked)
    assert event_wait.SLOTS.active == 1
    started = time.monotonic()
    degraded = client.get(f"/events?after={baseline}&wait=5", headers=ADMIN)
    took = time.monotonic() - started
    assert degraded.status_code == 200
    body = degraded.json()
    assert body["events"] == [] and body["next_after"] == baseline
    assert (
        body["wait"]["outcome"] == "capacity" and body["wait"]["elapsed_seconds"] == 0
    )
    assert took < 1
    activity.record(
        feed["writer"],
        actor_id=1,
        verb="noted",
        target_kind="issue",
        target_id=feed["public_issue"],
        commit=True,
    )
    waiter.join(timeout=5)
    assert waiter_box and waiter_box[0][0].json()["wait"]["outcome"] == "event"
    assert event_wait.SLOTS.active == 0


# --- a control for the waiter's own run (recovery R2.3) -----------------------------
#
# WHY: in the recovery acceptance run a seat waited on a question in a loop of
# 25-second waits, printing each wait's outcome. The operator sent its run a
# steer. Five answers in a row said `outcome: "timeout"`, each with the steer
# marked beside it, and the loop read "timeout" five times and kept waiting; the
# steer expired unread. Nothing had landed in the feed, and "timeout" was still
# the wrong word: something was asked of the waiter.

WAITING_RUN = "waiting-on-a-question"


def _seat_on_a_run(client: TestClient) -> dict:
    seat = onboard_agent(client)
    beat = client.put(
        "/agent-runs/heartbeat", json={"run_id": WAITING_RUN}, headers=bearer(seat)
    )
    assert beat.status_code == 200, beat.text
    return bearer(seat)


def _steer(client: TestClient) -> dict:
    made = client.post(
        "/run-controls",
        json={"run_id": WAITING_RUN, "kind": "steer", "payload": "Mind the README."},
        headers=ADMIN,
    )
    assert made.status_code == 201, made.text
    return made.json()


def test_a_steer_that_arrives_while_its_run_waits_ends_the_wait(feed, parked):
    client = feed["client"]
    seat = {**_seat_on_a_run(client), "X-Athena-Run": WAITING_RUN}
    cursor = client.get("/events", headers=ADMIN).json()["next_after"]
    thread, box = _get_in_thread(client, f"/events?after={cursor}&wait=5", seat)
    _until_parked(parked)
    assert not box  # parked: nothing is asked of it yet
    steer = _steer(client)
    thread.join(timeout=5)
    assert box, "the waiter never returned"
    response, took = box[0]
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["wait"]["outcome"] == "asked"
    assert 0 < body["wait"]["elapsed_seconds"] < 2 and took < 2
    # The steer's own event is the operator's, not the seat's to read: the
    # batch is empty and the cursor is where the seat left it.
    assert body["events"] == [] and body["next_after"] == cursor
    assert response.headers["X-Athena-Asked"] == (
        f"run_control={steer['id']}; kind=steer; total=1"
    )


def test_a_steer_already_waiting_does_not_cut_the_next_wait_short(feed):
    """A caller that keeps waiting without reading the steer is parked as it
    asked, so it is not answered in a spin, and each wait still says "asked"."""
    client = feed["client"]
    seat = {**_seat_on_a_run(client), "X-Athena-Run": WAITING_RUN}
    _steer(client)
    cursor = client.get("/events", headers=ADMIN).json()["next_after"]
    for _ in range(2):
        started = time.monotonic()
        waited = client.get(f"/events?after={cursor}&wait=1", headers=seat)
        assert time.monotonic() - started >= 0.9
        assert waited.status_code == 200, waited.text
        assert waited.json()["wait"]["outcome"] == "asked"
        assert waited.json()["wait"]["elapsed_seconds"] >= 0.9
        assert waited.json()["events"] == []


def test_a_steer_for_another_run_or_a_request_that_names_none_changes_nothing(
    feed, parked
):
    """A control is addressed to one run. A wait under another run, or one that
    names none, is not ended by it and is not marked; the operator who sent it
    reads it as what it is to them, an event in their feed."""
    client = feed["client"]
    seat = _seat_on_a_run(client)
    cursor = client.get("/events", headers=ADMIN).json()["next_after"]
    other = {**seat, "X-Athena-Run": "some-other-run"}
    waiters = []
    for headers in (seat, other, ADMIN):
        parked.clear()
        waiters.append(
            _get_in_thread(client, f"/events?after={cursor}&wait=2", headers)
        )
        _until_parked(parked)
    _steer(client)
    answers = []
    for thread, box in waiters:
        thread.join(timeout=5)
        assert box, "the waiter never returned"
        answers.append(box[0][0])
    for response in answers[:2]:
        assert response.json()["wait"]["outcome"] == "timeout"
        assert response.json()["wait"]["elapsed_seconds"] >= 1.9
        assert "X-Athena-Asked" not in response.headers
    assert answers[2].json()["wait"]["outcome"] == "event"
    assert [event["verb"] for event in answers[2].json()["events"]] == [
        "run_control_requested"
    ]
    assert "X-Athena-Asked" not in answers[2].headers


def test_an_acknowledged_steer_no_longer_marks_a_wait(feed):
    client = feed["client"]
    seat = {**_seat_on_a_run(client), "X-Athena-Run": WAITING_RUN}
    steer = _steer(client)
    read = client.post(
        f"/run-controls/{steer['id']}/acknowledge", json={}, headers=seat
    )
    assert read.status_code == 200, read.text
    cursor = client.get("/events", headers=ADMIN).json()["next_after"]
    waited = client.get(f"/events?after={cursor}&wait=1", headers=seat)
    assert waited.json()["wait"]["outcome"] == "timeout"


def test_the_mcp_tool_says_asked_and_how_to_read_it(feed):
    client = feed["client"]
    seat = _seat_on_a_run(client)
    steer = _steer(client)
    cursor = client.get("/events", headers=ADMIN).json()["next_after"]
    client.headers.update(seat)
    api = AthenaClient(client=client)
    api.set_run(WAITING_RUN)
    server = build_server(api, scopes={"read", "issue:write"})
    result = asyncio.run(
        server.call_tool("wait_for_events", {"after": cursor, "wait": 1})
    )
    waited = json.loads(result[0][0].text)
    assert waited["events"] == [] and waited["wait"]["outcome"] == "asked"
    assert waited["_asked"]["run_control"] == {"id": steer["id"], "kind": "steer"}
    assert waited["_asked"]["next"]["tool"] == "acknowledge_run_control"
    listed = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    described = " ".join(listed["wait_for_events"].description.split())
    assert "asked (a run control waits: see _asked)" in described


def test_the_mcp_tool_is_the_rest_call_and_keeps_its_bounds(feed):
    client, baseline = feed["client"], feed["baseline"]
    client.headers.update(feed["agent_headers"])
    api = AthenaClient(client=client)
    server = build_server(api, scopes={"read"})

    def call(name: str, **arguments):
        result = asyncio.run(server.call_tool(name, arguments))
        return json.loads(result[0][0].text)

    immediate = call("wait_for_events", after=baseline, wait=0)
    assert immediate == call("recent_events", after=baseline)
    with pytest.raises(ToolError):
        call(
            "wait_for_events",
            after=baseline,
            wait=event_wait.EVENT_WAIT_MAX_SECONDS + 1,
        )
    waited = call("wait_for_events", after=baseline, wait=1)
    assert waited["events"] == [] and waited["wait"]["outcome"] == "timeout"


# --- a parked request is not a slow request ------------------------------------------
#
# The slow-request log exists to catch reads that got slow. A request that was asked
# to park for 25 s is not slow, it is waiting; if every parked wait logged a WARNING
# the signal would drown in them. The route declares how long it parked and the
# timer excludes exactly that; real work past the threshold is still reported.


def _timed_app(threshold_ms: int, *, parked_ms: float):
    app = FastAPI()

    @app.get("/items/{item_id}")
    async def read_item(item_id: int, request: Request):
        await asyncio.sleep(0.05)
        request.state.parked_ms = parked_ms
        return {"item_id": item_id}

    app.add_middleware(SlowRequestLogMiddleware, threshold_ms=threshold_ms)
    return app


def _slow_records(caplog):
    return [r for r in caplog.records if "slow request" in r.getMessage()]


def test_time_declared_as_parked_is_excluded_from_the_slow_request_log(caplog):
    with caplog.at_level(logging.WARNING, logger="athena"):
        TestClient(_timed_app(10, parked_ms=1000.0)).get("/items/7")
    assert not _slow_records(caplog), caplog.text


def test_work_past_the_threshold_is_still_logged_and_names_the_parked_share(caplog):
    with caplog.at_level(logging.WARNING, logger="athena"):
        TestClient(_timed_app(10, parked_ms=1.0)).get("/items/7")
    records = _slow_records(caplog)
    assert len(records) == 1, caplog.text
    assert "parked 1ms" in records[0].getMessage()
    assert "/items/{item_id}" in records[0].getMessage()


def test_a_parked_events_request_does_not_log_as_slow(feed, caplog):
    client, baseline = feed["client"], feed["baseline"]
    with caplog.at_level(logging.WARNING, logger="athena"):
        timed_out = client.get(f"/events?after={baseline}&wait=2", headers=ADMIN)
    assert timed_out.json()["wait"]["outcome"] == "timeout"
    assert timed_out.json()["wait"]["elapsed_seconds"] >= 2
    assert not _slow_records(caplog), caplog.text
