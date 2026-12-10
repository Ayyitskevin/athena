"""The operator narrative for one issue — its existing history read as a run story.

An issue's audit trail already records every claim, handoff, and outcome; the
run-control inbox records operator steering of the runs that did the work; the
check-in table records those runs reporting in. An operator reviewing an issue
has had to read all three surfaces and stitch the story together by run id.

This projection does the stitching at READ time. It walks the issue's visible
activity, joins the claim handoffs, run controls, and check-ins belonging to
the runs on that trail, and returns one ordered list of typed signal items
(claim, checkin, ask, run control, handoff, evidence, outcome, edit). It creates no
table, no event source, no second timeline, and no ID namespace: every item
CITES the owning surface's own id (activity event id, handoff token, run
control id, run check-in) in ``source`` and names the owning read in ``via``.
Acting on an item means calling that surface — this projection never becomes a
write target, and no authority is inferred from the evidence it shows.

FAIL CLOSED, twice over:

- An activity verb with no signal mapping is never guessed at. It is counted
  in ``window.unclassified_events`` and left to the plain history view, so a
  future verb can never be silently misfiled under a known signal.
- Every lane is read through its owning surface's visibility: the activity
  trail is actor-gated exactly like the history page, run controls come from
  ``readable_controls`` (admin sees all, an agent sees its own, anyone else an
  empty lane), and check-ins are shown only to the admin cockpit that owns
  them. A lane the actor cannot see is reported in ``visibility`` instead of
  leaking or fabricating contents.

ONE CLOCK: everything derived from the current time — check-in reporting
state, control open/expired — is computed from a single per-request
``observed_at`` so freshness comparisons inside one response are honest.

PAGED BY EVENT (measured specification M9). Items are told newest first in the
order of the events they belong to: an activity item at its event, a handoff
and its evidence at the yield event, and a run control or check-in with the
first event at or after its moment (the ones newer than every event lead the
newest page). ``before`` (an event id) reads the story of the events below
it, and a page that leaves anything older out names the ``before`` that reads
on in ``next_before``. A page ends where one event's items end, so reading on
skips nothing; only when one event's items alone pass ``limit`` does the page
end inside them, after the event's own item, and its evidence or lane items
past the limit are not repeated. Consecutive renewals of one holder's lease
are one item, "lease renewed N times, last at T": on a long issue they were
most of the story.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import sqlite3

from athena.aegis import (
    claim_handoffs,
    completion_evidence,
    definition_of_done,
    issue_activity,
    issue_prior_texts,
    issues,
    lease_commands,
)
from athena.core import (
    access,
    activity,
    agent_run_checkins,
    db,
    identity,
    packet_time,
    run_control_commands,
    run_controls,
)

SCHEMA = "athena.issue_narrative.v1"

SIGNAL_CLAIM = "claim"
SIGNAL_CHECKIN = "checkin"
SIGNAL_ASK = "ask"
SIGNAL_RUN_CONTROL = "run_control"
SIGNAL_HANDOFF = "handoff"
SIGNAL_EVIDENCE = "evidence"
SIGNAL_OUTCOME = "outcome"
#: A change of the issue's title or body (F10). The item names the fields and
#: points at the read that returns the text the edit replaced; it carries none.
SIGNAL_EDIT = "edit"

#: Bounds on one build. The item list is a reading window, not a pager: when a
#: lane clips, the response says so rather than presenting a partial story as
#: the whole one (clipped-window completeness).
DEFAULT_LIMIT = 50
MAX_LIMIT = 200
EVENT_WINDOW = 500
CONTROLS_PER_RUN_LIMIT = 20
HANDOFF_WINDOW = 50

#: Deterministic tie-break order for items sharing one timestamp (activity
#: stamps are second-resolution, so a claim and its check-in routinely tie).
_SIGNAL_RANK = {
    SIGNAL_OUTCOME: 0,
    SIGNAL_HANDOFF: 1,
    SIGNAL_EVIDENCE: 2,
    SIGNAL_CLAIM: 3,
    SIGNAL_ASK: 4,
    SIGNAL_RUN_CONTROL: 5,
    SIGNAL_CHECKIN: 6,
    SIGNAL_EDIT: 7,
}

#: The only activity verbs the narrative reads as claim/outcome signals. A
#: yield recorded WITH a handoff is told by the handoff lane instead (it owns
#: the richer record), as is its resume; both still count as classified here.
_CLAIM_VERBS = {"claimed", "lease_renewed"}
#: An admin ending another account's lease (U3) is told as a claim signal: the
#: possession ended, and nothing was completed, so it is never an outcome.
_RELEASE_VERB = "lease_released"
_YIELD_VERB = "claim_yielded"
_RESUME_VERB = "claim_handoff_resumed"
_COMPLETE_VERB = "claim_completed"
_EDIT_VERB = issue_prior_texts.EDIT_VERB

#: Open control states read as an outstanding ask; anything past them is the
#: record of how the steering ended.
_ASK_STATES = {run_controls.STATE_REQUESTED, run_controls.STATE_ACKNOWLEDGED}


def _reported_completion_summary(actor_name: str, report: dict) -> str:
    """Expose reported counts without turning them into an overall assessment."""
    counts = []
    if "verdict" in report:
        counts.append(f"reported verdict {report['verdict']}")
    if "findings" in report:
        stated = ", ".join(
            f"{severity} {report['findings'][severity]}"
            for severity in lease_commands.COMPLETION_FINDING_SEVERITIES
            if severity in report["findings"]
        )
        counts.append(f"reported findings {stated}")
    for state in ("met", "not_met", "not_assessed", "inconclusive"):
        count = sum(result["state"] == state for result in report.get("results", []))
        if count:
            counts.append(f"{count} reported {state}")
    for field in ("unfinished", "uncertainty"):
        count = len(report.get(field, []))
        if count:
            counts.append(f"{count} reported {field}")
    reported_counts = f"{' · '.join(counts)}; " if counts else ""
    return (
        f"{actor_name} reported completion and released the claim; "
        f"{reported_counts}reported conditions and evidence are advisory"
    )


#: Where an item sits in the story, kept beside it while the page is built
#: and dropped before it is answered: the event it belongs to (``_ANCHOR``),
#: the oldest event it covers (``_FLOOR``: a collapsed run of renewals covers
#: several), and what it is to that event (``_KIND``): the event's own item
#: first, then a handoff's evidence, then the lane items that happened up to
#: it. A claim item also keeps its verb and detail, which the renewal
#: collapse reads.
_ANCHOR = "_anchor"
_FLOOR = "_floor"
_KIND = "_kind"
_VERB = "_verb"
_DETAIL = "_detail"
_PRIVATE = (_ANCHOR, _FLOOR, _KIND, _VERB, _DETAIL)
_OWN = 2
_EVIDENCE = 1
_LANE = 0
_RENEWED = "lease_renewed"


def _collapse_renewals(items: list[dict]) -> list[dict]:
    """Consecutive renewals by one holder as one item: "lease renewed N times,
    last at T". It cites the newest renewal and covers down to the oldest."""
    out: list[dict] = []
    index = 0
    while index < len(items):
        item = items[index]
        end = index + 1
        if item.get(_VERB) == _RENEWED:
            while (
                end < len(items)
                and items[end].get(_VERB) == _RENEWED
                and items[end]["actor"] == item["actor"]
            ):
                end += 1
        run = items[index:end]
        if len(run) == 1:
            out.append(item)
        else:
            oldest = run[-1]
            name = item["actor"]["name"] if item["actor"] is not None else None
            out.append(
                {
                    **item,
                    "summary": f"{name} lease renewed {len(run)} times, last at "
                    f"{packet_time.rfc3339(item['at'])} ({item[_DETAIL]})",
                    "renewals": len(run),
                    "first_at": oldest["at"],
                    _FLOOR: oldest[_FLOOR],
                }
            )
        index = end
    return out


def _page_end(items: list[dict], limit: int) -> int:
    """How many of ``items`` one page shows: ``limit``, moved back to where
    one event's items end, so the next page's ``before`` never splits a
    handoff from its evidence or an event from the lane items told with it.
    When one event's items alone pass ``limit``, the page is ``limit`` of
    them: the event's own item comes first, and what follows it is cut."""
    if len(items) <= limit:
        return len(items)
    end = limit
    while end > 0 and items[end - 1][_FLOOR] == items[end][_ANCHOR]:
        end -= 1
    return end or limit


def _trail_runs(
    conn: sqlite3.Connection, issue_id: int, *, actor: dict | None
) -> set[str]:
    """The run ids of the issue's events ``actor`` may see. Every page reads
    the same set: a run's control or check-in is told with the event at or
    after its moment, on whichever page that is, which need not hold one of
    the run's own events."""
    gate, params = access.event_visibility_clause(conn, actor, alias="a")
    clauses = ["a.target_kind = 'issue'", "a.target_id = ?", "a.run_id IS NOT NULL"]
    values: list[object] = [issue_id]
    if gate:
        clauses.append(f"({gate})")
        values.extend(params)
    rows = conn.execute(
        "SELECT DISTINCT a.run_id FROM activity a WHERE " + " AND ".join(clauses),
        values,
    ).fetchall()
    return {str(row["run_id"]) for row in rows}


def _bounded_limit(limit: int) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("limit must be an integer")
    if limit < 1:
        raise ValueError("limit must be positive")
    return min(limit, MAX_LIMIT)


def _actor_ref(actor_id: int | None, name: str | None) -> dict | None:
    if actor_id is None:
        return None
    return {"id": actor_id, "name": name}


def _edit_item(
    conn: sqlite3.Connection, base: dict, event: dict, issue_id: int
) -> dict:
    """One title or body edit: who, when, which fields, and where its prior text
    is read. An imported edit, or one recorded before prior texts were kept, has
    none: ``changed`` and ``prior_text`` are null."""
    fact = (
        issue_activity.prior_text_for_event(conn, int(event["id"]))
        if event["imported_at"] is None
        else None
    )
    changed = None if fact is None else fact["changed"]
    what = " and ".join(changed) if changed else "title or body"
    summary = f"{event['actor_name']} edited the {what}"
    if event.get("reverses_event_id"):
        summary += f", undoing event #{event['reverses_event_id']}"
    return {
        **base,
        "signal": SIGNAL_EDIT,
        "state": None,
        "summary": summary,
        "changed": changed,
        "prior_text": (
            None
            if fact is None
            else issue_prior_texts.prior_text_pointer(issue_id, int(event["id"]))
        ),
    }


def build_issue_narrative(
    conn: sqlite3.Connection,
    issue_id: int,
    *,
    actor: dict | None,
    limit: int = DEFAULT_LIMIT,
    before: int | None = None,
    collapse_renewals: bool = True,
    now: datetime | None = None,
) -> dict | None:
    """One run narrative for one issue, or None when no such issue exists.

    Read-only; runs inside one transaction so the joined lanes are a single
    snapshot, and takes one injectable clock so every derived freshness in the
    response agrees with ``observed_at``. The actor gates visibility exactly as
    the owning surfaces do — this projection adds no read authority of its own.

    ``before`` (an event id) tells the story of the visible events below it;
    ``next_before`` names the next page's, or is null when nothing older is
    left. ``collapse_renewals=False`` keeps each renewal its own item, for the
    browser timeline, where each event is a checkpoint of its own.
    """
    bounded = _bounded_limit(limit)
    if before is not None and (
        isinstance(before, bool) or not isinstance(before, int) or before < 1
    ):
        raise ValueError("before must be a positive event id")
    with db.transaction(conn):
        return _build(
            conn,
            issue_id,
            actor=actor,
            limit=bounded,
            before=before,
            collapse=collapse_renewals,
            now=now,
        )


def _build(
    conn: sqlite3.Connection,
    issue_id: int,
    *,
    actor: dict | None,
    limit: int,
    before: int | None,
    collapse: bool,
    now: datetime | None,
) -> dict | None:
    issue = issues.get_issue(conn, issue_id)
    if issue is None:
        return None
    observed_now = datetime.now(UTC) if now is None else now
    observed_at = run_controls.stamp(observed_now)
    window = _event_window(conn, issue_id, actor=actor, before=before)
    # --- the handoff lane: the owning record for yields that carried one ----
    handoff_history = claim_handoffs.list_handoffs(
        conn, issue_id, limit=HANDOFF_WINDOW, before_event_id=before
    )
    handoffs = handoff_history["items"]
    # The runs whose controls and check-ins a page may tell: every run on the
    # visible trail (a page keeps those told with its own events).
    run_ids = _trail_runs(conn, issue_id, actor=actor)
    run_ids.update(str(event["run_id"]) for event in window.events if event["run_id"])

    items, unclassified = _event_items(
        conn, issue, issue_id, window.events, handoffs, actor=actor
    )
    items.extend(_handoff_items(handoffs, issue_id))
    # --- run controls, through the owning surface's visibility --------------
    can_see_controls = actor is not None and (
        identity.is_admin(actor) or bool(actor.get("is_agent"))
    )
    controls_clipped = False
    if actor is not None and can_see_controls:
        control_items, controls_clipped = _run_control_items(
            conn, actor, sorted(run_ids), window, now=observed_now
        )
        items.extend(control_items)
    # --- check-ins: the admin cockpit's lane, shown to no one else ----------
    can_see_checkins = actor is not None and identity.is_admin(actor)
    if can_see_checkins:
        items.extend(_checkin_items(conn, sorted(run_ids), window, now=observed_now))

    page, clipped, next_before = _paged(
        items, limit=limit, collapse=collapse, floor=window.floor
    )
    return {
        "schema": SCHEMA,
        "issue_id": issue_id,
        # The single clock every derived freshness in this response used.
        "observed_at": observed_at,
        "items": page,
        "limit": limit,
        "clipped": clipped,
        "next_before": next_before,
        "window": {
            "event_limit": EVENT_WINDOW,
            "events_clipped": window.clipped,
            "handoff_limit": HANDOFF_WINDOW,
            "handoffs_clipped": bool(handoff_history["clipped"]),
            "controls_per_run_limit": CONTROLS_PER_RUN_LIMIT,
            "controls_clipped": controls_clipped,
            # Visible events the narrative deliberately did not type — the
            # fail-closed count that keeps unknown signals out of the story.
            "unclassified_events": unclassified,
        },
        "visibility": {
            # Which lanes this actor may see at all, per the owning surfaces.
            "run_controls": can_see_controls,
            "checkins": can_see_checkins,
        },
    }


@dataclass(frozen=True, slots=True)
class _EventWindow:
    """The part of the issue's trail one page reads, and where lane items sit in it."""

    events: list[dict]
    clipped: bool
    # The oldest event this page reads, when older ones are left for the next
    # (0: the window reaches the first visible event).
    floor: int
    stamps: list[tuple[str, int]]
    # The newest visible event below the window: a lane item at or before its
    # moment is told with an older event, on an older page.
    below_at: str | None
    # A lane item newer than every event leads the newest page, just above its
    # newest event; a page below `before` tells none (a newer page did).
    top: int
    before: int | None

    def lane_anchor(self, at: object) -> int | None:
        """The event a run control or check-in is told with: the first of this
        page at or after its moment. None: another page tells it."""
        moment = str(at)
        later = [eid for when, eid in self.stamps if when >= moment]
        if not later:
            return self.top if self.before is None else None
        if self.below_at is not None and moment <= self.below_at:
            return None
        return min(later)


def _event_window(
    conn: sqlite3.Connection, issue_id: int, *, actor: dict | None, before: int | None
) -> _EventWindow:
    """The issue's own trail below ``before``, gated exactly like the history page."""
    rows = activity.list_activity(
        conn,
        target_kind="issue",
        target_id=issue_id,
        before_id=before,
        limit=EVENT_WINDOW + 1,
        actor=actor,
    )
    clipped = len(rows) > EVENT_WINDOW
    events = rows[:EVENT_WINDOW]
    stamps = [(str(event["created_at"]), int(event["id"])) for event in events]
    return _EventWindow(
        events=events,
        clipped=clipped,
        floor=int(events[-1]["id"]) if clipped else 0,
        stamps=stamps,
        below_at=str(rows[EVENT_WINDOW]["created_at"]) if clipped else None,
        top=max((eid for _, eid in stamps), default=0) + 1,
        before=before,
    )


def _event_items(
    conn: sqlite3.Connection,
    issue: dict,
    issue_id: int,
    events: list[dict],
    handoffs: list[dict],
    *,
    actor: dict | None,
) -> tuple[list[dict], int]:
    """The items the issue's own events tell, and how many events none tells."""
    told_yields = {h["yielded"]["event_id"] for h in handoffs}
    told_resumes = {
        h["resumed"]["event_id"] for h in handoffs if h["resumed"] is not None
    }
    items: list[dict] = []
    unclassified = 0
    for event in events:
        item = _event_item(
            conn, issue, issue_id, event, actor=actor, told_yields=told_yields
        )
        if item is not None:
            # Every item so far is its event's own.
            item[_ANCHOR] = item[_FLOOR] = int(item["source"]["id"])
            item[_KIND] = _OWN
            items.append(item)
        elif event["verb"] == _RESUME_VERB:
            # Classified, but narrated by the handoff lane's own record. A resume
            # event whose handoff fell outside the handoff window fails closed to
            # the plain event rather than invent the link.
            if event["id"] not in told_resumes:
                unclassified += 1
        elif event["verb"] != _YIELD_VERB:
            # A yield with a handoff is told by the handoff lane; anything
            # else the narrative does not type.
            unclassified += 1
    return items, unclassified


def _event_item(
    conn: sqlite3.Connection,
    issue: dict,
    issue_id: int,
    event: dict,
    *,
    actor: dict | None,
    told_yields: set,
) -> dict | None:
    """The item one event of the trail tells, or None when it tells none itself."""
    verb = event["verb"]
    base = {
        "at": event["created_at"],
        "actor": _actor_ref(event["actor_id"], event["actor_name"]),
        "run_id": event["run_id"],
        "source": {"kind": "activity", "id": event["id"]},
        "via": f"GET /activity?target_kind=issue&target_id={issue_id}",
    }
    if verb in _CLAIM_VERBS:
        return {
            **base,
            "signal": SIGNAL_CLAIM,
            "state": None,
            "summary": f"{event['actor_name']} {verb.replace('_', ' ')} "
            f"({event['detail']})",
            _VERB: verb,
            _DETAIL: event["detail"],
        }
    if verb == _RELEASE_VERB:
        return {
            **base,
            "signal": SIGNAL_CLAIM,
            "state": None,
            "summary": f"{event['actor_name']} released another account's "
            f"lease ({event['detail']})",
        }
    if verb == _COMPLETE_VERB:
        return _completion_item(conn, issue, issue_id, event, base, actor=actor)
    if verb == _YIELD_VERB and event["id"] not in told_yields:
        # A yield with no handoff ends the run's involvement — an outcome.
        # A yield WITH one is told by the handoff lane.
        return {
            **base,
            "signal": SIGNAL_OUTCOME,
            "state": "claim_yielded",
            "summary": f"{event['actor_name']} yielded the claim "
            f"without a handoff ({event['detail']})",
        }
    if verb == _EDIT_VERB:
        return _edit_item(conn, base, event, issue_id)
    return None


def _completion_item(
    conn: sqlite3.Connection,
    issue: dict,
    issue_id: int,
    event: dict,
    base: dict,
    *,
    actor: dict | None,
) -> dict:
    """A completed claim: its report, the evidence checks and the checklist."""
    report = lease_commands.reported_completion(event)
    item = {
        **base,
        "signal": SIGNAL_OUTCOME,
        "state": "claim_completed",
        "summary": (
            _reported_completion_summary(event["actor_name"], report)
            if report is not None
            else f"{event['actor_name']} completed the claim ({event['detail']})"
        ),
    }
    if report is not None:
        item["reported_completion"] = report
    checks = completion_evidence.evidence_checks(conn, issue_id, report)
    if checks is not None:
        item["evidence_checks"] = checks
    covered = definition_of_done.coverage(
        conn, issue["project_id"], actor=actor, report=report
    )
    if covered is not None:
        item["checklist_coverage"] = covered
    return item


def _handoff_items(handoffs: list[dict], issue_id: int) -> list[dict]:
    """Each handoff, told at its yield, and the evidence it carried."""
    items: list[dict] = []
    for handoff in handoffs:
        yielded = handoff["yielded"]
        at_yield = {
            _ANCHOR: int(yielded["event_id"]),
            _FLOOR: int(yielded["event_id"]),
        }
        items.append(
            {
                "signal": SIGNAL_HANDOFF,
                "at": yielded["created_at"],
                "actor": _actor_ref(yielded["actor_id"], yielded["actor_name"]),
                "run_id": yielded["run_id"],
                "state": handoff["state"],
                "summary": (
                    f"handoff ({handoff['reason']}): {handoff['note']}"
                    if handoff["note"]
                    else f"handoff ({handoff['reason']})"
                ),
                "source": {"kind": "claim_handoff", "id": handoff["handoff_token"]},
                "via": f"GET /issues/{issue_id}/work-context",
                "lease_generation": handoff["lease_generation"],
                "yield_event_id": yielded["event_id"],
                "resume_event_id": (
                    None
                    if handoff["resumed"] is None
                    else handoff["resumed"]["event_id"]
                ),
                **at_yield,
                _KIND: _OWN,
            }
        )
        for ref in handoff["evidence"]:
            items.append(
                {
                    "signal": SIGNAL_EVIDENCE,
                    "at": yielded["created_at"],
                    "actor": _actor_ref(yielded["actor_id"], yielded["actor_name"]),
                    "run_id": yielded["run_id"],
                    "state": None,
                    "summary": str(ref),
                    "source": {
                        "kind": "claim_handoff",
                        "id": handoff["handoff_token"],
                    },
                    "via": f"GET /issues/{issue_id}/work-context",
                    **at_yield,
                    _KIND: _EVIDENCE,
                }
            )
    return items


def _run_control_items(
    conn: sqlite3.Connection,
    actor: dict,
    run_ids: list[str],
    window: _EventWindow,
    *,
    now: datetime,
) -> tuple[list[dict], bool]:
    """The run controls of these runs this page tells, and whether any run had
    more than the per-run limit."""
    items: list[dict] = []
    clipped = False
    for run_id in run_ids:
        controls = run_control_commands.readable_controls(
            conn,
            actor=actor,
            run_id=run_id,
            limit=CONTROLS_PER_RUN_LIMIT + 1,
            now=now,
        )
        clipped = clipped or (len(controls) > CONTROLS_PER_RUN_LIMIT)
        for control in controls[:CONTROLS_PER_RUN_LIMIT]:
            anchor = window.lane_anchor(control["created_at"])
            if anchor is None:
                continue
            open_ask = control["state"] in _ASK_STATES
            items.append(
                {
                    "signal": SIGNAL_ASK if open_ask else SIGNAL_RUN_CONTROL,
                    "at": control["created_at"],
                    "actor": _actor_ref(
                        control["requested_by"], control["requested_by_name"]
                    ),
                    "run_id": control["run_id"],
                    "state": control["state"],
                    "summary": (
                        f"{control['kind']} for run {control['run_id']} — "
                        f"{control['state']}"
                    ),
                    "source": {"kind": "run_control", "id": control["id"]},
                    "via": f"GET /run-controls/{control['id']}",
                    _ANCHOR: anchor,
                    _FLOOR: anchor,
                    _KIND: _LANE,
                }
            )
    return items, clipped


def _checkin_items(
    conn: sqlite3.Connection,
    run_ids: list[str],
    window: _EventWindow,
    *,
    now: datetime,
) -> list[dict]:
    """The check-ins of these runs this page tells."""
    items: list[dict] = []
    checkins = agent_run_checkins.list_checkins_for_runs(conn, run_ids=run_ids, now=now)
    for run_id in sorted(checkins):
        for checkin in checkins[run_id]:
            anchor = window.lane_anchor(checkin["last_seen_at"])
            if anchor is None:
                continue
            items.append(
                {
                    "signal": SIGNAL_CHECKIN,
                    "at": checkin["last_seen_at"],
                    "actor": _actor_ref(checkin["agent_id"], None),
                    "run_id": checkin["run_id"],
                    "state": checkin["reporting_state"],
                    "summary": (
                        f"run {checkin['run_id']} last reported "
                        f"{checkin['age_seconds']}s before observed_at "
                        f"({checkin['reporting_state']})"
                    ),
                    "source": {
                        "kind": "agent_run_checkin",
                        "id": checkin["run_id"],
                        "agent_id": checkin["agent_id"],
                    },
                    "via": "GET /activity/agent-runs",
                    _ANCHOR: anchor,
                    _FLOOR: anchor,
                    _KIND: _LANE,
                }
            )
    return items


def _paged(
    items: list[dict], *, limit: int, collapse: bool, floor: int
) -> tuple[list[dict], bool, int | None]:
    """The page of items, whether more follow, and the event to read on below."""
    # Newest first, in the order of the events the items belong to; within one
    # event its own item, then evidence, then the lane items up to it, each by
    # moment, then the fixed signal rank, then the source.
    items.sort(
        key=lambda item: (
            item[_ANCHOR],
            item[_KIND],
            str(item["at"]),
            _SIGNAL_RANK[item["signal"]],
            str(item["source"]["id"]),
        ),
        reverse=True,
    )
    if collapse:
        items = _collapse_renewals(items)
    shown = _page_end(items, limit)
    page, rest = items[:shown], items[shown:]
    # Read on below the page's oldest event. A handoff older than the window
    # is still told here (its own record), so a page that reached it reads on
    # below the window's oldest event instead, skipping none of those between.
    next_before = (
        max(page[-1][_FLOOR], floor) if rest and page else floor if floor else None
    )
    if next_before == 0:
        next_before = None
    for item in items:
        for key in _PRIVATE:
            item.pop(key, None)
    return page, bool(rest), next_before
