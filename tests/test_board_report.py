"""The board report decides what is built next, so its numbers must be the trail's.

``scripts/prune_evidence.py --board`` reads a real database and says where work
waited and what failed (docs/plans/BOARD_SPEC.md). Its output is meant to leave
the machine the database cannot, and money and work follow from it, so two
mistakes matter most: a number that is quietly wrong, and a word that should not
have been printed. One test drives a real app, so the report reads the events
Athena writes; the rest write the trail directly, to choose the times.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sqlite3
import sys

from fastapi.testclient import TestClient
import pytest
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

from athena.aegis import issue_activity, issue_commands, leases, ready_queue
from athena.core import db, reported_usage

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "athena_board_report", ROOT / "scripts" / "prune_evidence.py"
)
assert _SPEC is not None and _SPEC.loader is not None
script = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = script
_SPEC.loader.exec_module(script)

ANN, SOL, TERRA, ROBOT = 1, 2, 3, 4
GENERATION, TOKEN = "a" * 32, "b" * 32


class Trail:
    """A migrated database whose events are written with chosen times."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn = db.connect(path)
        db.migrate(self.conn)
        for email, agent in (
            ("ann@e.com", 0),
            ("sol@e.com", 1),
            ("terra@e.com", 1),
            (issue_commands.AUTOMATION_ACTOR_EMAIL, 1),
        ):
            self.conn.execute(
                "INSERT INTO users (email, name, role, is_agent) "
                "VALUES (?, 'N', 'member', ?)",
                (email, agent),
            )

    def issue(self, filed: str = "2026-12-01 00:00:00", closed: bool = False) -> int:
        return int(
            self.conn.execute(
                "INSERT INTO issues (title, status, created_by, created_at) "
                "VALUES ('t', ?, 1, ?)",
                ("done" if closed else "open", filed),
            ).lastrowid
            or 0
        )

    def event(self, issue: int, actor: int, verb: str, at: str, **extra) -> int:
        fields = {"detail": "", "imported_at": None, "run_id": None, **extra}
        return int(
            self.conn.execute(
                "INSERT INTO activity (actor_id, verb, target_kind, target_id, "
                "created_at, detail, imported_at, run_id, visibility_restricted) "
                "VALUES (?, ?, 'issue', ?, ?, ?, ?, ?, 0)",
                (actor, verb, issue, at, *fields.values()),
            ).lastrowid
            or 0
        )

    def ask(self, issue: int, actor: int, at: str, reason: str = "needs_input") -> None:
        """A yield as the schema's triggers require it: from a live lease."""
        self.conn.execute(
            "INSERT INTO issue_leases (issue_id, holder_id, expires_at, generation) "
            "VALUES (?, ?, '9999-01-01 00:00:00', ?)",
            (issue, actor, GENERATION),
        )
        detail = f"generation {GENERATION}; handoff {TOKEN}; {reason}: q"
        event = self.event(issue, actor, "claim_yielded", at, detail=detail)
        self.conn.execute(
            "INSERT INTO issue_claim_handoffs (handoff_token, issue_id, "
            "yield_event_id, lease_generation, reason, attempted_work, "
            "evidence_json, blocking_question, resume_instructions) "
            "VALUES (?, ?, ?, ?, ?, 'w', '[\"e\"]', 'q', 'r')",
            (TOKEN, issue, event, GENERATION, reason),
        )
        self.conn.execute("DELETE FROM issue_leases WHERE issue_id = ?", (issue,))

    def read(self):
        self.conn.commit()
        reader = script._connect(self.path)
        try:
            return script.read_board(reader)
        finally:
            reader.close()


@pytest.fixture
def trail(tmp_path):
    made = Trail(tmp_path / "board.db")
    yield made
    made.conn.close()


# ── the report reads what Athena writes ─────────────────────────────────────


def _ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def _claimed(client, agent, title, run=None):
    body = {"title": title, "body": "SECRET-BODY", "assignee_id": agent["user"]["id"]}
    issue = _ok(client.post("/issues", json=body, headers=ADMIN), 201)["id"]
    headers = bearer(agent, run=run)
    tag = client.get(f"/issues/{issue}", headers=headers).headers["etag"]
    lease = _ok(
        client.post(f"/issues/{issue}/claim", headers={**headers, "If-Match": tag}),
        201,
    )
    return issue, lease["generation"]


def _play(tmp_path):
    """One agent asks, is answered, finishes one issue whole and leaves one open;
    a finished one is reopened."""
    app, path = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client, name="SECRET-PERSON")
        sol = onboard_agent(client, name="SECRET-AGENT")
        asked, generation = _claimed(client, sol, "SECRET-TITLE one")
        question = {
            "generation": generation,
            "reason": "needs_input",
            "attempted_work": "SECRET-WORK",
            "evidence": ["SECRET-EVIDENCE"],
            "blocking_question": "SECRET-QUESTION?",
            "resume_instructions": "SECRET-RESUME",
        }
        _ok(
            client.post(f"/issues/{asked}/yield", json=question, headers=bearer(sol)),
            201,
        )
        _ok(
            client.post(
                f"/issues/{asked}/comments",
                json={"body": "SECRET-ANSWER"},
                headers=ADMIN,
            ),
            201,
        )
        for title, close in (
            ("SECRET-TITLE two", "done"),
            ("SECRET-TITLE three", None),
        ):
            issue, generation = _claimed(client, sol, title, run="SECRET-RUN")
            body = {
                "generation": generation,
                "usage": {"estimated_cost": 1.5, "currency": "USD"},
            }
            if close:
                body["close_status"] = close
                finished = issue
            _ok(
                client.post(
                    f"/issues/{issue}/complete",
                    json=body,
                    headers=bearer(sol, run="SECRET-RUN"),
                )
            )
        for status in ("open", "done"):
            _ok(
                client.patch(
                    f"/issues/{finished}", json={"status": status}, headers=ADMIN
                )
            )
    return path


def test_a_real_boards_events_are_the_ones_the_report_reads(tmp_path):
    """Every shape the report depends on, as the app writes it: the verbs, the
    handoff row, the closing that follows a completion, the reopening, and usage
    inside a completion report."""
    path = _play(tmp_path)
    conn = script._connect(path)
    try:
        report = script.read_board(conn)
    finally:
        conn.close()
    total = report.total
    assert (total.issues, total.done, total.open, total.claims) == (3, 1, 2, 3)
    assert (total.questions.total, len(total.questions.answered)) == (1, 1)
    assert total.questions.by_person == 1
    # The one closed with its completion was left for nobody.
    assert (total.completions.total, len(total.completions.open)) == (1, 1)
    assert total.failures == {script.REOPENED: 1}
    assert total.claims_with_usage == 2
    assert report.costs == {"USD": 3.0}


def test_the_report_names_nothing_and_nobody(tmp_path, capsys):
    """It is made to be shared, so a title, a name, a comment, a question, a run,
    an address or the database's own path is a leak."""
    path = _play(tmp_path)
    log = tmp_path / "serve.log"
    log.write_text(
        "request id=a1 actor=2 tool=my_desk method=GET route=/desk status=200 "
        "code=- ms=1.0\n"
    )
    assert script.main([str(path), "--board", "--log", str(log)]) == 0
    out = capsys.readouterr().out
    assert "Board report" in out and "account 2 1" in out
    for leak in ("SECRET", "@e.com", str(tmp_path), path.name):
        assert leak not in out


# ── waits ───────────────────────────────────────────────────────────────────


def test_a_wait_runs_from_the_handover_to_another_accounts_answer(trail):
    issue = trail.issue()
    trail.ask(issue, SOL, "2026-12-01 00:00:00")
    trail.event(issue, SOL, "commented", "2026-12-01 01:00:00")  # the asker's own
    trail.event(issue, ROBOT, "commented", "2026-12-01 02:00:00")  # Automation
    trail.event(issue, TERRA, "labeled", "2026-12-01 03:00:00")  # not an answer
    trail.event(issue, ANN, "commented", "2026-12-01 06:00:00")
    trail.event(issue, ANN, "commented", "2026-12-01 09:00:00")  # already answered
    waits = trail.read().total.questions
    assert (waits.answered, waits.withdrawn, waits.open) == ([6.0], [], [])
    assert waits.by_person == 1


def test_another_agents_answer_is_counted_and_is_not_a_persons(trail):
    issue = trail.issue()
    trail.ask(issue, SOL, "2026-12-01 00:00:00")
    trail.event(issue, TERRA, "claimed", "2026-12-01 02:00:00")
    waits = trail.read().total.questions
    assert (waits.answered, waits.by_person) == ([2.0], 0)


def test_only_a_yield_for_input_is_a_question(trail):
    issue = trail.issue()
    trail.ask(issue, SOL, "2026-12-01 00:00:00", reason="capacity")
    assert trail.read().total.questions.total == 0


def test_taking_the_work_back_ends_a_wait_without_an_answer(trail):
    issue = trail.issue()
    trail.ask(issue, SOL, "2026-12-01 00:00:00")
    trail.event(issue, SOL, "claimed", "2026-12-01 05:00:00")
    waits = trail.read().total.questions
    assert (waits.answered, waits.withdrawn, waits.open) == ([], [5.0], [])


def test_a_wait_still_open_is_measured_to_the_boards_last_event(trail):
    asked, other = trail.issue(), trail.issue()
    trail.event(asked, SOL, "claim_completed", "2026-12-01 00:00:00")
    trail.event(other, ANN, "commented", "2026-12-11 00:00:00")
    report = trail.read()
    assert report.as_of == "2026-12-11 00:00:00"
    assert report.total.completions.open == [240.0]
    assert report.total.completions.late


def test_imported_events_are_another_deployments_history(trail):
    issue = trail.issue()
    told = "2026-12-02 00:00:00"
    trail.ask(issue, SOL, "2026-12-01 00:00:00")
    trail.event(issue, ANN, "commented", "2026-12-01 01:00:00", imported_at=told)
    trail.event(issue, SOL, "lease_lapsed", "2026-12-30 00:00:00", imported_at=told)
    report = trail.read()
    assert report.as_of == "2026-12-01 00:00:00"
    assert report.total.questions.answered == []
    assert not report.total.failures


def test_waits_still_open_are_not_left_out_of_the_estimate():
    """Two quick answers and three still waiting after ten days: over the ended
    ones alone every wait was an hour, which is the opposite of what happened."""
    waits = script.Waits(answered=[1.0, 1.0], open=[240.0] * 3)
    assert waits.unanswered_after(script.LATE_AFTER) == pytest.approx(0.6)
    assert waits.answered_within(0.5) is None
    assert waits.slow and waits.late


def test_the_estimate_matches_a_worked_kaplan_meier_table():
    """Answers at 1, 3 and 5 hours; one withdrawn at 2, one still open at 4. At
    risk 5, 3, 1, so the share left is 4/5, then 8/15, then 0."""
    waits = script.Waits(answered=[1.0, 3.0, 5.0], withdrawn=[2.0], open=[4.0])
    assert waits.unanswered_after(1) == pytest.approx(4 / 5)
    assert waits.unanswered_after(4) == pytest.approx(8 / 15)
    assert waits.unanswered_after(5) == 0
    assert waits.answered_within(0.5) == 5.0
    assert not waits.slow and not waits.late


def test_what_nobody_has_waited_for_yet_is_not_called_on_time():
    waits = script.Waits(answered=[1.0], open=[2.0])
    assert waits.unanswered_after(script.LATE_AFTER) is None
    assert not waits.late


# ── failures ────────────────────────────────────────────────────────────────


def test_failures_are_a_rate_over_the_claims_of_the_same_issues(trail):
    november = trail.issue("2026-11-20 00:00:00")
    december = trail.issue("2026-12-01 00:00:00")
    for n in range(4):
        trail.event(november, SOL, "claimed", f"2026-12-02 0{n}:00:00")
    trail.event(december, SOL, "claimed", "2026-12-02 05:00:00")
    trail.event(november, ANN, "lease_lapsed", "2026-12-02 06:00:00")
    report = trail.read()
    lapsed = script.FAILURE_VERBS["lease_lapsed"]
    # By the month the issue was filed, whenever the claim was made.
    assert report.months["2026-11"].per_hundred_claims(lapsed) == 25.0
    assert report.months["2026-12"].per_hundred_claims(lapsed) == 0.0
    assert report.total.per_hundred_claims(lapsed) == 20.0


def test_a_failure_at_its_line_is_marked_and_one_below_is_not():
    cell = script._failure_cell(script.REOPENED)
    at_the_line = script.Board(claims=100)
    at_the_line.failures[script.REOPENED] = 1
    below = script.Board(claims=101)
    below.failures[script.REOPENED] = 1
    assert cell(at_the_line) == "1 (1.0)*"
    assert not cell(below).endswith("*")


# ── the report's own rules are Athena's ─────────────────────────────────────


def test_the_rules_it_restates_are_the_ones_athena_uses():
    """The script runs without Athena installed, so it carries copies. A copy that
    drifted would count the wrong events and look the same."""
    assert script.ANSWER_VERBS == ready_queue.ANSWER_VERBS
    assert script.AUTOMATION_EMAIL == issue_commands.AUTOMATION_ACTOR_EMAIL
    assert script.USAGE_MARKER == reported_usage.USAGE_MARKER
    assert script.COMPLETION_MARKER == issue_activity.COMPLETION_REPORT_MARKER
    assert leases.LAPSE_VERB in script.FAILURE_VERBS


def test_every_failure_it_counts_is_an_event_the_code_writes():
    """A verb nobody writes counts zero, and zero here means "not worth testing"."""
    source = (ROOT / "src/athena/aegis/issue_activity.py").read_text()
    for verb in script.FAILURE_VERBS:
        assert f'verb="{verb}"' in source


# ── reading a database that is in use, or too old ───────────────────────────


def test_what_a_running_server_wrote_last_is_read(tmp_path):
    """While it has a connection open, its newest commits can be in the -wal file,
    which an immutable open ignores without a word."""
    path = tmp_path / "live.db"
    server = db.connect(path)
    try:
        db.migrate(server)
        server.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        server.execute(
            "INSERT INTO users (email, name, role) VALUES ('a@e.com', 'A', 'admin')"
        )
        server.commit()
        assert path.with_name("live.db-wal").stat().st_size > 0
        reader = script._connect(path)
        try:
            assert reader.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                reader.execute("DELETE FROM users")
        finally:
            reader.close()
    finally:
        server.close()


def test_a_path_with_a_character_a_uri_reads_is_opened_as_itself(tmp_path):
    folder = tmp_path / "what? #1"
    folder.mkdir()
    db.migrate(db.connect(folder / "a.db"))
    script._connect(folder / "a.db").execute("SELECT COUNT(*) FROM users")


def test_a_database_that_cannot_answer_says_so(tmp_path, capsys):
    """A zero it could not have measured would read as "this never happens"."""
    old = tmp_path / "old.db"
    conn = sqlite3.connect(old)
    conn.execute("CREATE TABLE issues (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    assert script.main([str(old), "--board"]) == 1
    said = capsys.readouterr()
    assert "run_controls" in said.err and "issues.status_closed" in said.err
    assert said.out == ""

    unused = tmp_path / "unused.db"
    conn = db.connect(unused)
    db.migrate(conn)
    conn.close()
    assert script.main([str(unused), "--board"]) == 1
    assert "no recorded work" in capsys.readouterr().err
