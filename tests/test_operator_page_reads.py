"""The operator's pages read only what they show (M8).

The dashboard, its navigation badge and its fleet-attention card are polled
every ten seconds by every signed-in operator tab. Measured on a one-year
ledger of one fleet (73,000 events, 1,500 issues) with three seats each holding
a claim, the three answered in 128, 37 and 102 ms, and every one of the reads
below grew with history the page never shows (M8 of
docs/plans/archive/MEASURED_SPEC.md; the report is docs/plans/reports/measured-2026-12-04.md):

- **A held claim's run state** (``run_state._facts``) asked for the run's newest
  work with ``run_id = ?`` among other terms, and SQLite, without statistics,
  chose ``idx_activity_kind_id``: every issue event in the workspace, per claim,
  on the badge, the card and the dashboard. Its newest claim act walked the
  holder's whole trail down ``idx_activity_actor``. Each now reads the run's own
  events (``idx_activity_run``), or an untagged claim's issue's
  (``idx_activity_target``), by name.
- **The stale in-progress lane** (the card) **and newly stalled** (the
  dashboard's "since you last looked") grouped every native work event in the
  workspace by issue to find each issue's last work. 0096 stores that value
  (``issues.last_work_at``) and indexes the idle key; both now read the open
  issues off ``idx_issues_closed_idle``, and newly stalled reads only the range
  of the idle key it lists.
- **To check** (every desk read and the dashboard) walked every issue that was
  not archived, open or closed, with its correlated reads on each. It now reads
  the open issues, and the issues completed inside the closed window
  (``idx_activity_verb_window``), and no other.
- **The operator's last run** (``desk._last_run``) walked every event the
  operator ever wrote, newest first, looking for one tagged with a run; a
  browser-only operator has none, and forge events land as the admin who
  registered the source. 0102's index holds the run-tagged rows alone.

House style (docs/PERFORMANCE.md): each plan names what must not appear in it,
with and without statistics; the work tests count SQLite's virtual-machine
steps on a small and a large history; the answers are pinned equal to the reads
they replace. Nothing here is timed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
import sqlite3

import pytest

from athena.aegis import desk, operator_since, ready_queue, run_state, work_progress
from athena.core import db

NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
_TS = "%Y-%m-%d %H:%M:%S"

ADMIN, SEAT, MEMBER, OTHER_SEAT = 1, 2, 3, 4
RUN = "mcp-0123456789ab"
DONE = "mcp-ba9876543210"


def _ago(**delta) -> str:
    return (NOW - timedelta(**delta)).strftime(_TS)


class Recording:
    """A connection that remembers every statement it is asked to run."""

    def __init__(self, inner: sqlite3.Connection):
        self._inner = inner
        self.statements: list[tuple[str, list]] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def execute(self, sql, params=()):
        self.statements.append((sql, list(params)))
        return self._inner.execute(sql, params)


def _plan(conn: sqlite3.Connection, sql: str, params: list) -> list[str]:
    return [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]


def _steps(conn: sqlite3.Connection, read) -> int:
    """SQLite virtual-machine steps one read takes: work, not time."""
    count = [0]

    def tick() -> int:
        count[0] += 1
        return 0

    conn.set_progress_handler(tick, 1)
    try:
        read()
    finally:
        conn.set_progress_handler(None, 1)
    return count[0]


#: Statistics for the indexes these statements choose between, as ANALYZE
#: wrote them on two real-sized workspaces. A test workspace is too small for
#: its own statistics to steer the planner as a real one's do, so after its own
#: ANALYZE these rows replace them. The first group is the seeded 10,000-issue
#: fleet workspace's (tests/test_history_bounded_reads.py); the second is the
#: one-year ledger M8 was measured on (73,000 events, 2,561 runs), for the
#: indexes the fleet workspace's rows do not name.
STATISTICS = {
    ("activity", "idx_activity_kind_id"): "65058 65058 1",
    ("activity", "idx_activity_actor"): "65058 9294 1",
    ("activity", "idx_activity_target"): "65058 65058 7 1",
    ("activity", "idx_activity_verb_window"): "65058 7229 276 276",
    ("issues", "idx_issues_status"): "10000 5000",
    ("issues", "idx_issues_archived"): "10000 371",
    ("issues", "idx_issues_project"): "10000 1429",
    ("issues", "idx_issues_assignee"): "10000 1429",
    ("issues", "idx_issues_idle"): "10000 304 154 1",
    ("issues", "idx_issues_closed_idle"): "10000 304 152 77 1",
    ("activity", "idx_activity_run"): "72824 29",
    ("activity", "idx_activity_actor_run"): "40107 13369 1",
    ("issues", "idx_issues_created_by"): "1500 1500",
    ("issues", "idx_issues_parent"): "1500 1500",
}


def _analyze(path: Path) -> None:
    """Run ANALYZE, as an operator might, and put the real-sized statistics in
    place. No Athena database has statistics unless someone runs it."""
    conn = db.connect(path)
    try:
        conn.execute("ANALYZE")
        for (table, index), stat in STATISTICS.items():
            conn.execute(
                "DELETE FROM sqlite_stat1 WHERE tbl = ? AND idx = ?", (table, index)
            )
            conn.execute(
                "INSERT INTO sqlite_stat1 (tbl, idx, stat) VALUES (?, ?, ?)",
                (table, index, stat),
            )
        conn.commit()
    finally:
        conn.close()


ANALYZED = pytest.mark.parametrize(
    "analyzed", [False, True], ids=["no-statistics", "analyzed"]
)


# --- the workspace ---------------------------------------------------------


def _workspace(path: Path) -> sqlite3.Connection:
    """The operator (an admin), a seat and a second seat (agents), a member;
    a public project the seats work in and a private one only the admin
    sees."""
    conn = db.connect(path)
    db.migrate(conn)
    for email, name, role, agent in (
        ("op@e.com", "Operator", "admin", 0),
        ("sol@e.com", "Sol", "member", 1),
        ("mo@e.com", "Mo", "member", 0),
        ("ari@e.com", "Ari", "member", 1),
    ):
        conn.execute(
            "INSERT INTO users (email, name, role, is_agent) VALUES (?, ?, ?, ?)",
            (email, name, role, agent),
        )
    conn.execute(
        "INSERT INTO projects (key, name, visibility, created_by, activity_scope_key)"
        " VALUES ('P', 'Public', 'public', 1, '0123456789abcdef0123456789abcdef')"
    )
    conn.execute(
        "INSERT INTO projects (key, name, visibility, created_by, activity_scope_key)"
        " VALUES ('Q', 'Private', 'private', 1, 'fedcba9876543210fedcba9876543210')"
    )
    conn.commit()
    return conn


def _user(conn: sqlite3.Connection, user_id: int) -> dict:
    return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def _issue(
    conn: sqlite3.Connection,
    *,
    status: str = "in_progress",
    project: int | None = 1,
    created: str | None = None,
    assignee: int | None = SEAT,
    archived: bool = False,
) -> int:
    issue_id = conn.execute(
        "INSERT INTO issues (title, status, project_id, created_by, assignee_id, "
        "created_at, archived_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "work",
            status,
            project,
            ADMIN,
            assignee,
            created or _ago(days=60),
            _ago(days=1) if archived else None,
        ),
    ).lastrowid
    assert issue_id is not None
    return issue_id


def _event(
    conn: sqlite3.Connection,
    issue_id: int,
    verb: str,
    *,
    actor: int = SEAT,
    at: str | None = None,
    run: str | None = None,
    imported: bool = False,
    detail: str = "",
    kind: str = "issue",
) -> int:
    stamp = at or _ago(days=30)
    event_id = conn.execute(
        "INSERT INTO activity (actor_id, verb, target_kind, target_id, detail, "
        "created_at, imported_at, run_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (actor, verb, kind, issue_id, detail, stamp, stamp if imported else None, run),
    ).lastrowid
    assert event_id is not None
    return event_id


def _complete(conn, issue_id, *, actor=SEAT, at=None, imported=False) -> int:
    return _event(
        conn,
        issue_id,
        "claim_completed",
        actor=actor,
        at=at,
        imported=imported,
        detail="generation " + "a" * 32,
    )


def _history(conn: sqlite3.Connection, issues: int, events_each: int) -> None:
    """History no operator page shows: closed issues long since done, each with
    a trail of work and claims by both seats, under old runs, and of the
    operator's own writes, which carry no run (a browser-only operator's never
    do)."""
    for _ in range(issues):
        issue_id = _issue(conn, status="done", created=_ago(days=300))
        for n in range(events_each):
            actor = (SEAT, OTHER_SEAT, ADMIN)[n % 3]
            _event(
                conn,
                issue_id,
                ("commented", "claimed", "lease_renewed", "changed_status")[n % 4],
                actor=actor,
                at=_ago(days=200, minutes=n),
                run=None if actor == ADMIN else f"mcp-old{n % 7:09d}",
            )
        _complete(conn, issue_id, at=_ago(days=199))
        _event(conn, issue_id, "commented", actor=ADMIN, at=_ago(days=198))
    conn.commit()


def _held_claim(conn: sqlite3.Connection, *, run: str | None) -> int:
    """An issue the seat holds now, claimed and worked on under ``run``."""
    issue_id = _issue(conn, status="in_progress", created=_ago(days=2))
    _event(conn, issue_id, "claimed", at=_ago(minutes=20), run=run)
    _event(conn, issue_id, "commented", at=_ago(minutes=10), run=run)
    conn.execute(
        "INSERT INTO issue_leases (issue_id, holder_id, claimed_at, expires_at, "
        "generation) VALUES (?, ?, ?, ?, ?)",
        (issue_id, SEAT, _ago(minutes=20), _ago(minutes=-20), f"{issue_id:032x}"),
    )
    conn.commit()
    return issue_id


# --- the statements and their plans ------------------------------------------


def _statements(conn: sqlite3.Connection, read, marker: str) -> list[tuple[str, list]]:
    recording = Recording(conn)
    read(recording)
    found = [s for s in recording.statements if marker in s[0]]
    assert found, recording.statements
    return found


def _facts_statements(conn, issue_id, run):
    return _statements(
        conn,
        lambda c: run_state.state_for_claim(
            c, holder_id=SEAT, run_id=run, issue_id=issue_id, now=NOW
        ),
        "",
    )


def _stale_statement(conn, actor):
    (found,) = _statements(
        conn,
        lambda c: work_progress.build_progress(c, actor=actor, now=NOW),
        "stale_total",
    )
    return found


def _stalled_statement(conn, actor, since_at):
    (found,) = _statements(
        conn,
        lambda c: operator_since._stalled(c, actor=actor, since_at=since_at, now=NOW),
        "stalled_total",
    )
    return found


def _to_check_statement(conn, actor):
    (found,) = _statements(
        conn,
        lambda c: ready_queue.build_to_check(c, actor=actor, now=NOW),
        "lane_total",
    )
    return found


def _last_run_statement(conn, user_id):
    (found,) = _statements(conn, lambda c: desk._last_run(c, user_id), "run_id")
    return found


def _touches(plan: list[str], alias: str) -> list[str]:
    return [step for step in plan if re.match(rf"(SCAN|SEARCH) {alias}\b", step)]


def _scans(plan: list[str]) -> set[str]:
    """The aliases a plan reads by a scan."""
    return {step.split()[1] for step in plan if step.startswith("SCAN ")}


def _setup(tmp_path: Path, analyzed: bool) -> tuple[sqlite3.Connection, dict]:
    path = tmp_path / "pages.db"
    conn = _workspace(path)
    _history(conn, 6, 8)
    held = _held_claim(conn, run=RUN)
    untagged = _held_claim(conn, run=None)
    finished = _issue(conn, status="in_progress", created=_ago(days=3))
    _event(conn, finished, "claimed", at=_ago(hours=5), run=DONE)
    _event(conn, finished, "claim_completed", at=_ago(hours=4), run=DONE)
    conn.commit()
    conn.close()
    if analyzed:
        _analyze(path)
    return db.connect(path), {"held": held, "untagged": untagged}


@ANALYZED
def test_a_claims_run_state_reads_the_runs_own_events_not_the_trail(tmp_path, analyzed):
    conn, made = _setup(tmp_path, analyzed)
    try:
        for issue_id, run, index, seek in (
            (made["held"], RUN, "idx_activity_run", "(run_id=?)"),
            (
                made["untagged"],
                None,
                "idx_activity_target",
                "(target_kind=? AND target_id=?)",
            ),
        ):
            trail_reads = 0
            for sql, params in _facts_statements(conn, issue_id, run):
                plan = _plan(conn, sql, params)
                # No statement of the run's facts walks the workspace's issue
                # events, the holder's whole trail, or any table that keeps
                # history (a scan of the leases, which are open work, may be
                # planned on a small workspace with statistics).
                assert not any("idx_activity_kind_id" in s for s in plan), plan
                assert not any("idx_activity_actor" in s for s in plan), plan
                assert _scans(plan) <= {"l"}, plan
                if "FROM activity a INDEXED BY" in sql:
                    trail_reads += 1
                    # The run's newest work and newest claim act: the run's own
                    # events (or the untagged claim's issue's), newest first,
                    # and no sort.
                    assert _touches(plan, "a") == [
                        f"SEARCH a USING INDEX {index} {seek}"
                    ], plan
                    assert not any("TEMP B-TREE" in s for s in plan), plan
            assert trail_reads == 2
        # A run whose newest claim act was a completion also asks whether it
        # holds a live lease again: the holder's leases, each one's newest
        # claim down its issue's own trail.
        statements = _statements(
            conn,
            lambda c: run_state.state_for_run(c, agent_id=SEAT, run_id=DONE, now=NOW),
            "",
        )
        assert any("FROM issue_leases l" in sql for sql, _ in statements)
        for sql, params in statements:
            plan = _plan(conn, sql, params)
            assert not any("idx_activity_kind_id" in s for s in plan), plan
            assert not any("idx_activity_actor" in s for s in plan), plan
            assert _scans(plan) <= {"l"}, plan
    finally:
        conn.close()


@ANALYZED
def test_the_stale_lane_and_newly_stalled_read_open_issues_not_the_trail(
    tmp_path, analyzed
):
    conn, _ = _setup(tmp_path, analyzed)
    try:
        for who in (ADMIN, MEMBER):
            actor = _user(conn, who)
            for sql, params in (
                _stale_statement(conn, actor),
                _stalled_statement(conn, actor, None),
                _stalled_statement(conn, actor, _ago(days=3)),
            ):
                assert "FROM activity" not in sql and "JOIN activity" not in sql
                plan = _plan(conn, sql, params)
                issues_read = _touches(plan, "i")
                # The open issues that are not archived, off the open/closed
                # idle index; never the issues table, never every issue that
                # is not archived.
                assert len(issues_read) == 1, plan
                assert issues_read[0].startswith(
                    "SEARCH i USING INDEX idx_issues_closed_idle "
                    "(archived_at=? AND status_closed=?"
                ), plan
            # Newly stalled seeks the idle key's range it lists.
            sql, params = _stalled_statement(conn, actor, _ago(days=3))
            assert _touches(_plan(conn, sql, params), "i") == [
                "SEARCH i USING INDEX idx_issues_closed_idle (archived_at=? AND "
                "status_closed=? AND <expr>>? AND <expr><?)"
            ]
    finally:
        conn.close()


@ANALYZED
def test_to_check_reads_open_issues_and_the_windows_completions(tmp_path, analyzed):
    conn, _ = _setup(tmp_path, analyzed)
    try:
        for who in (ADMIN, MEMBER, SEAT):
            sql, params = _to_check_statement(conn, _user(conn, who))
            plan = _plan(conn, sql, params)
            # The candidates: open issues off their index, and the issues of
            # native completions since the window began off the verb and time
            # index. Every other read is a seek by key or into one issue's
            # own trail.
            assert _touches(plan, "oi") == [
                "SEARCH oi USING COVERING INDEX idx_issues_closed_idle "
                "(archived_at=? AND status_closed=?)"
            ], plan
            assert _touches(plan, "wc") == [
                "SEARCH wc USING INDEX idx_activity_verb_window "
                "(verb=? AND created_at>?)"
            ], plan
            # Each candidate's issue (and, in the visibility gate, the
            # completion's) is read by its key.
            assert _touches(plan, "i"), plan
            assert set(_touches(plan, "i")) == {
                "SEARCH i USING INTEGER PRIMARY KEY (rowid=?)"
            }, plan
            # Each candidate's newest settlement, and any answer after it, is a
            # seek into that issue's own trail.
            for alias in ("ts", "rqa"):
                (step,) = _touches(plan, alias)
                assert step.startswith(
                    f"SEARCH {alias} USING INDEX idx_activity_target "
                    "(target_kind=? AND target_id=?"
                ), plan
            assert not any("idx_activity_kind_id" in s for s in plan), plan
            assert not any("idx_issues_archived" in s for s in plan), plan
            # No issue or event is reached by a scan. (After ANALYZE SQLite
            # may scan the projects table, a handful of rows, for the join to
            # an issue's project; that is not history.)
            history = ("i", "oi", "tp", "tc", "ts", "wc", "rqa", "tu")
            assert not any(
                re.match(rf"SCAN ({'|'.join(history)})\b", s) for s in plan
            ), plan
    finally:
        conn.close()


@ANALYZED
def test_the_last_run_is_one_seek_of_the_run_tagged_rows(tmp_path, analyzed):
    conn, _ = _setup(tmp_path, analyzed)
    try:
        for who in (ADMIN, SEAT):
            sql, params = _last_run_statement(conn, who)
            assert _plan(conn, sql, params) == [
                "SEARCH activity USING INDEX idx_activity_actor_run (actor_id=?)"
            ]
    finally:
        conn.close()


# --- the work does not grow with history the pages do not show ---------------


def _reads(conn: sqlite3.Connection, made: dict) -> dict:
    admin = _user(conn, ADMIN)
    return {
        "run state, tagged": lambda: run_state.state_for_claim(
            conn, holder_id=SEAT, run_id=RUN, issue_id=made["held"], now=NOW
        ),
        "run state, untagged": lambda: run_state.state_for_claim(
            conn, holder_id=SEAT, run_id=None, issue_id=made["untagged"], now=NOW
        ),
        "progress lanes": lambda: work_progress.build_progress(
            conn, actor=admin, now=NOW
        ),
        "newly stalled": lambda: operator_since._stalled(
            conn, actor=admin, since_at=_ago(days=3), now=NOW
        ),
        "to check": lambda: ready_queue.build_to_check(conn, actor=admin, now=NOW),
        "last run": lambda: desk._last_run(conn, ADMIN),
    }


@pytest.mark.parametrize("analyzed", [False, True], ids=["no-statistics", "analyzed"])
def test_the_work_of_each_read_does_not_grow_with_the_history(tmp_path, analyzed):
    """Twelve times the history, all of it closed and old: the same work. Before
    M8 the run state, the two stale reads and the operator's last run each grew
    with every event, and to check with every issue."""
    measured: dict[str, list[int]] = {}
    for name, size in (("small", 4), ("large", 48)):
        path = tmp_path / f"{name}.db"
        conn = _workspace(path)
        _history(conn, size, 10)
        made = {
            "held": _held_claim(conn, run=RUN),
            "untagged": _held_claim(conn, run=None),
        }
        stale = _issue(conn, status="in_progress", created=_ago(days=40))
        _event(conn, stale, "commented", at=_ago(days=9))
        finished = _issue(conn, status="in_progress", created=_ago(days=20))
        _complete(conn, finished, at=_ago(days=1))
        conn.commit()
        conn.close()
        if analyzed:
            _analyze(path)
        conn = db.connect(path)
        try:
            for label, read in _reads(conn, made).items():
                read()
                measured.setdefault(label, []).append(_steps(conn, read))
        finally:
            conn.close()
    for label, (small, large) in measured.items():
        assert small > 0, label
        # The history is the closed issues' trails and the closed issues
        # themselves; what is left is a few steps of index boundary.
        assert large <= small * 1.2 + 20, (label, small, large)


# --- the answers are the reads they replace ------------------------------------


def _unbounded_to_check(conn: sqlite3.Connection, actor: dict) -> list[tuple]:
    """build_to_check's rows as the read stood before M8: every issue that is
    not archived."""
    me = int(actor["id"])
    vis_sql, vis_params = ready_queue._visibility(conn, actor)
    from athena.aegis import leases
    from athena.core import access

    gate, gate_params = access.event_visibility_clause(conn, actor, alias="tc")
    answered, answered_params = ready_queue.answered_sql(
        issue_ref="i.id",
        after_ref="tc.id",
        settler_ref="tc.actor_id",
        answerer_sql=ready_queue.ANSWERS_FOR_SQL,
    )
    settlements = ", ".join(f"'{verb}'" for verb in ready_queue.SETTLEMENT_VERBS)
    rows = conn.execute(
        "SELECT i.id, tc.actor_id, tc.created_at, i.status_closed "
        "FROM issues i LEFT JOIN issues tp ON tp.id = i.parent_id "
        "JOIN activity tc ON tc.id = (SELECT ts.id FROM activity ts "
        "WHERE ts.target_kind = 'issue' AND ts.target_id = i.id "
        f"AND ts.verb IN ({settlements}) AND ts.imported_at IS NULL "
        "ORDER BY ts.id DESC LIMIT 1) "
        "JOIN users tu ON tu.id = tc.actor_id "
        "WHERE i.archived_at IS NULL "
        "AND (i.status_closed = 0 OR tc.created_at >= ?) "
        "AND tc.verb = 'claim_completed' AND tc.actor_id != ? "
        "AND (i.created_by = ? OR i.assignee_id = ? "
        "OR tp.created_by = ? OR tp.assignee_id = ? "
        "OR EXISTS (SELECT 1 FROM issue_contributors td "
        "WHERE td.issue_id = i.id AND td.user_id = tc.actor_id "
        "AND td.added_by = ?)) "
        f"AND NOT {answered} AND NOT {leases.live_lease_sql('i.id')}"
        f"{vis_sql}{f' AND ({gate})' if gate else ''} "
        "ORDER BY tc.id ASC",
        [
            leases.clock_stamp(NOW - ready_queue.TO_CHECK_CLOSED_WINDOW),
            *[me] * 6,
            *answered_params,
            leases.clock_stamp(NOW),
            *vis_params,
            *gate_params,
        ],
    ).fetchall()
    return [tuple(row) for row in rows]


def test_to_check_lists_exactly_what_the_unbounded_read_listed(tmp_path):
    conn = _workspace(tmp_path / "check.db")
    _history(conn, 3, 4)
    made = {}
    made["open"] = _issue(conn)
    _complete(conn, made["open"], at=_ago(days=40))
    made["closed in window"] = _issue(conn, status="done")
    _complete(conn, made["closed in window"], at=_ago(days=6))
    made["closed long ago"] = _issue(conn, status="done")
    _complete(conn, made["closed long ago"], at=_ago(days=8))
    made["answered"] = _issue(conn)
    _complete(conn, made["answered"], at=_ago(days=3))
    _event(conn, made["answered"], "commented", actor=ADMIN, at=_ago(days=2))
    made["archived"] = _issue(conn, archived=True)
    _complete(conn, made["archived"], at=_ago(days=2))
    made["imported completion"] = _issue(conn, status="done")
    _complete(conn, made["imported completion"], at=_ago(days=1), imported=True)
    made["private"] = _issue(conn, project=2)
    _complete(conn, made["private"], at=_ago(days=1))
    made["by the operator"] = _issue(conn, assignee=MEMBER)
    _complete(conn, made["by the operator"], actor=ADMIN, at=_ago(days=1))
    made["yielded after"] = _issue(conn, status="done")
    _complete(conn, made["yielded after"], at=_ago(days=3))
    _event(conn, made["yielded after"], "claim_yielded", at=_ago(days=2))
    made["backlog"] = _issue(conn, project=None, status="done")
    _complete(conn, made["backlog"], actor=OTHER_SEAT, at=_ago(hours=5))
    conn.commit()
    listed = set()
    for who in (ADMIN, SEAT, MEMBER, OTHER_SEAT):
        actor = _user(conn, who)
        lane = ready_queue.build_to_check(conn, actor=actor, now=NOW, limit=50)
        rows = [
            (item["issue"]["id"], item["completed_by"]["id"], item["completed_at"])
            for item in lane["items"]
        ]
        reference = _unbounded_to_check(conn, actor)
        assert rows == [row[:3] for row in reference], who
        assert lane["total"] == len(reference)
        listed.update(rows)
    # The workspace exercises the window: open and closed-inside it are listed,
    # closed-outside, answered, archived, imported and yielded are not.
    ids = {row[0] for row in listed}
    assert made["open"] in ids and made["closed in window"] in ids
    assert made["private"] in ids and made["backlog"] in ids
    for absent in (
        "closed long ago",
        "answered",
        "archived",
        "imported completion",
        "yielded after",
    ):
        assert made[absent] not in ids, absent
    conn.close()


def _grouped_stalled(conn, since_at: str | None) -> list[tuple]:
    """operator_since._stalled's rows as the read stood before M8: every
    native work event grouped by issue."""
    verbs = ",".join("?" for _ in work_progress.SUBSTANTIVE_WORK_VERBS)
    stale_before = _ago(days=work_progress.STALE_WORK_DAYS)
    clauses = [
        "i.archived_at IS NULL",
        "COALESCE(ps.category, CASE i.status WHEN 'open' THEN 'todo' "
        "WHEN 'in_progress' THEN 'doing' WHEN 'done' THEN 'done' ELSE 'doing' END)"
        " = 'doing'",
        "COALESCE(w.last_work_at, i.created_at) < ?",
    ]
    params: list[object] = [*work_progress.SUBSTANTIVE_WORK_VERBS, stale_before]
    if since_at is not None:
        crossed = (
            datetime.strptime(since_at, _TS)
            - timedelta(days=work_progress.STALE_WORK_DAYS)
        ).strftime(_TS)
        clauses.append("COALESCE(w.last_work_at, i.created_at) >= ?")
        params.append(crossed)
    rows = conn.execute(
        "SELECT i.id, COALESCE(w.last_work_at, i.created_at), w.last_work_at "
        "FROM issues i LEFT JOIN project_statuses ps "
        "ON ps.project_id = i.project_id AND ps.name = i.status "
        "LEFT JOIN (SELECT a.target_id, MAX(a.created_at) AS last_work_at "
        "FROM activity a WHERE a.target_kind = 'issue' AND a.imported_at IS NULL "
        f"AND a.verb IN ({verbs}) GROUP BY a.target_id) w ON w.target_id = i.id "
        f"WHERE {' AND '.join(clauses)} ORDER BY 2, i.id",
        params,
    ).fetchall()
    return [tuple(row) for row in rows]


def test_newly_stalled_lists_exactly_what_the_grouped_read_listed(tmp_path):
    """Including the native-only rule: an imported event, a page event with
    the issue's id and a bookkeeping verb move no issue across the threshold."""
    conn = _workspace(tmp_path / "stalled.db")
    _history(conn, 3, 4)
    plain = _issue(conn, created=_ago(days=9))  # never worked: creation counts
    worked = _issue(conn, created=_ago(days=30))
    _event(conn, worked, "commented", at=_ago(days=8))
    recent = _issue(conn, created=_ago(days=30))
    _event(conn, recent, "issue_edited", at=_ago(days=2))
    imported = _issue(conn, created=_ago(days=30))
    _event(conn, imported, "commented", at=_ago(days=9))
    _event(conn, imported, "commented", at=_ago(days=1), imported=True)
    page_twin = _issue(conn, created=_ago(days=30))
    _event(conn, page_twin, "commented", at=_ago(days=1), kind="page")
    pulse = _issue(conn, created=_ago(days=30))
    _event(conn, pulse, "lease_renewed", at=_ago(hours=1))
    long_idle = _issue(conn, created=_ago(days=90))
    _issue(conn, status="open", created=_ago(days=30))  # to-do, not doing
    _issue(conn, archived=True, created=_ago(days=30))
    conn.commit()
    admin = _user(conn, ADMIN)
    for since_at in (None, _ago(days=3), _ago(days=40)):
        items, total = operator_since._stalled(
            conn, actor=admin, since_at=since_at, now=NOW
        )
        reference = _grouped_stalled(conn, since_at)
        assert total == len(reference)
        assert [
            (item["issue"]["id"], item["idle_since"], item["last_work_at"])
            for item in items
        ] == reference[: operator_since.ROW_LIMIT]
    everything = {row[0] for row in _grouped_stalled(conn, None)}
    assert {plain, worked, imported, page_twin, pulse, long_idle} <= everything
    assert recent not in everything
    conn.close()


def test_the_operators_last_run_is_the_same_newest_run_tagged_write(tmp_path):
    conn = _workspace(tmp_path / "run.db")
    _history(conn, 3, 6)
    assert desk._last_run(conn, ADMIN) is None
    issue_id = _issue(conn)
    _event(conn, issue_id, "commented", actor=ADMIN, at=_ago(hours=3), run="mcp-op")
    _event(conn, issue_id, "commented", actor=ADMIN, at=_ago(hours=2))
    conn.commit()
    assert desk._last_run(conn, ADMIN) == {
        "run_id": "mcp-op",
        "last_write_at": _ago(hours=3),
    }
    newest = conn.execute(
        "SELECT run_id, created_at FROM activity WHERE actor_id = ? "
        "AND run_id IS NOT NULL AND imported_at IS NULL ORDER BY id DESC LIMIT 1",
        (SEAT,),
    ).fetchone()
    assert desk._last_run(conn, SEAT) == {
        "run_id": newest["run_id"],
        "last_write_at": newest["created_at"],
    }
    conn.close()


def test_each_read_has_a_row_in_the_plan_table():
    performance = Path(__file__).resolve().parent.parent / "docs" / "PERFORMANCE.md"
    text = performance.read_text()
    for name in (
        "run_state._facts",
        "work_progress._stale_in_progress",
        "operator_since._stalled",
        "ready_queue.build_to_check",
        "desk._last_run",
    ):
        assert f"`{name}`" in text and "tests/test_operator_page_reads.py" in text, name
