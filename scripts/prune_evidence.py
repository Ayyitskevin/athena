#!/usr/bin/env python3
"""Gather the usage evidence a prune review needs, from a real Athena database.

`docs/PRUNE_LEDGER.md` asks one question per subsystem — when was this last really
used? — and that question cannot be answered from the repository. Source code tells
you a feature EXISTS; only a database that someone has been working in tells you
whether anyone reached for it. So the ledger's evidence column is produced here,
against the dogfood deployment, rather than written by hand from memory.

    python scripts/prune_evidence.py /path/to/athena.db
    python scripts/prune_evidence.py /path/to/athena.db --markdown   # ledger table

Read-only: pointing this at a live deployment cannot disturb it, and what the
server wrote last is read too (see `_connect`).

**What this measures, and what it cannot.** Two kinds of evidence are collected:
row counts for the tables a subsystem owns, and the most recent activity event
carrying one of its verbs. Both are positive evidence — they show use. Neither can
prove disuse, and the difference matters:

  * A subsystem with **no verbs and no tables of its own** (a pure read surface: a
    graph view, a search page, an export) leaves no trace in the database at all.
    Zero here means "unmeasurable by this script", NOT "unused". Those rows are
    marked `n/a` rather than `0`, because a reviewer skimming a column of zeroes
    will not stop to make that distinction, and a wrong cut is much more expensive
    than a wrong keep.
  * A count of zero on a subsystem that DOES write means nobody has used it in this
    database. That is real evidence, and it is still not proof: a quarterly feature
    used once a year looks identical to a dead one over a single quarter.

Which is the point of a standing ledger rather than a one-time audit. Run it each
quarter, and it is the TREND that carries the argument — three consecutive quarters
of nothing is a case; one is a data point.

**The request log fills the read gap** (`--log`, repeatable). athena-serve logs
one line per request, and a request athena-mcp sent names the tool that sent it
(`tool=`, operator specification O3.3). So the log shows what the database cannot:
which tools agents and the operator actually called, reads included, and how often
each was refused. The report lists, for each profile, the tools it offers that nobody
called. The same caution applies: a tool nobody called in a fortnight is a
candidate, not a verdict.

    python scripts/prune_evidence.py /path/to/athena.db --log serve.log

**The board report** (`--board`) asks a different question of the same database:
where did the work wait, and what went wrong. It prints counts and durations by the
month an issue was filed, and no title, name, comment, path or project, so its
output can be shared where the database cannot. `docs/plans/BOARD_SPEC.md` says what
each number decides; a `*` marks one that crosses its line.

    python scripts/prune_evidence.py /path/to/athena.db --board --log serve.log
"""

from __future__ import annotations

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import datetime
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Subsystem:
    """One reviewable unit: what it is, and where its footprints are.

    Grouped by what a reviewer would decide about as a whole, not by module
    boundaries — parking "the answerability ledger" means parking its table, its
    routes and its web surface together, and a ledger that split those into three
    rows would be asking three questions that only have one answer.
    """

    name: str
    summary: str
    #: Tables this subsystem owns. Row counts are positive evidence of use.
    tables: tuple[str, ...] = ()
    #: Activity verbs it writes. The most recent one dates its last real use.
    verbs: tuple[str, ...] = ()
    #: Route prefixes, for the surface column. Not evidence — cost.
    routes: tuple[str, ...] = ()
    #: True when the subsystem writes nothing: a pure read surface, invisible to
    #: this script by construction. Reported as `n/a`, never as zero.
    read_only: bool = False
    #: Count events whose `imported_at` is set. Off by default, because imported
    #: rows are usually ANOTHER deployment's history and crediting them here would
    #: report work this deployment never did. Forge inbound is the exception that
    #: forced the flag to exist: its events land as imported history BY DESIGN
    #: ("Athena's record of what it was told"), so the default filter reported it
    #: as never used — an argument to cut a working subsystem, from a bug.
    counts_imported: bool = False
    notes: str = ""
    extras: dict[str, str] = field(default_factory=dict)


#: The subsystem map. Deliberately hand-written rather than derived: deciding what
#: counts as one reviewable thing IS the judgement a ledger exists to support, and
#: a generated grouping would quietly re-answer it every time the code moved.
SUBSYSTEMS: tuple[Subsystem, ...] = (
    Subsystem(
        "issues (Aegis core)",
        "Issues, comments, labels, links, projects — the product.",
        tables=(
            "issues",
            "comments",
            "issue_labels",
            "issue_links",
            "projects",
        ),
        verbs=(
            "created",
            "commented",
            "changed_status",
            "assigned",
            "unassigned",
            "labeled",
            "unlabeled",
            "linked",
            "unlinked",
            "issue_edited",
            "changed_priority",
            "archived",
            "reopened",
        ),
        routes=("/issues", "/aegis", "/projects", "/labels"),
    ),
    Subsystem(
        "pages (Mentor core)",
        "Pages, versions, spaces, page comments — the knowledge half.",
        tables=("pages", "page_versions", "spaces", "page_comments", "page_labels"),
        verbs=(
            "page_created",
            "page_edited",
            "page_commented",
            "page_archived",
            "page_moved",
            "page_learning_recorded",
            "space_created",
        ),
        routes=("/pages", "/mentor", "/spaces"),
    ),
    Subsystem(
        "agent supervision",
        "Leases, claims, check-ins, workers, budgets, approvals, run controls — "
        "the fleet loop, and the differentiator VISION names.",
        tables=(
            "issue_leases",
            "issue_claim_handoffs",
            "agent_run_checkins",
            "agent_workers",
            "agent_budgets",
            "approval_requests",
            "run_controls",
            "run_bindings",
        ),
        # Verified against the codebase's verb vocabulary rather than guessed. The
        # first draft of this list invented `claim_started`-style names and reported
        # ZERO events against a demo database that plainly exercises supervision —
        # which is why test_prune_evidence now fails on any verb the code never
        # writes.
        verbs=(
            "claimed",
            "claim_completed",
            "claim_yielded",
            "lease_renewed",
            "claim_handoff_resumed",
            "worker_registered",
            "worker_stopped",
            "worker_kill_requested",
            "approval_requested",
            "approval_approved",
            "approval_rejected",
            "approval_policy_set",
            "agent_budget_set",
            "agent_budget_exhausted",
            "run_control_requested",
            "run_control_acknowledged",
            "run_control_completed",
        ),
        routes=("/workers", "/approvals", "/run-controls", "/agent-runs", "/fleet"),
    ),
    Subsystem(
        "activity trail",
        "The append-only event log and its chain — the thing the campaign called "
        "the product. Everything else writes through it.",
        tables=("activity", "activity_chain"),
        verbs=(),
        routes=("/activity", "/events"),
        notes="Measured by total row count; every other subsystem's verbs live here.",
    ),
    Subsystem(
        "tables of the cut subsystems",
        "Rows that automation rules, outbound webhooks, saved filters and "
        "sprints left behind. Their code is gone and their tables were kept.",
        # `automation_state` and `automation_schedule_state` are deliberately NOT
        # here: the migration seeds each with a singleton row, so they read 1 on a
        # database nobody has ever touched. A table that can never read zero is not
        # evidence of anything. test_prune_evidence pins the rule by asserting every
        # measurable subsystem reads zero on a freshly migrated database.
        tables=(
            "automation_rules",
            "automation_schedule_firings",
            "automation_schedule_occurrences",
            "webhooks",
            "saved_filters",
            "sprints",
        ),
        verbs=(),
        routes=(),
        notes="No surface reads or writes these tables now; a project's export "
        "still carries its sprints, and its delete takes them. The count is what "
        "a migration that dropped them would delete.",
    ),
    Subsystem(
        "forge inbound",
        "Signed inbound delivery from a code forge, and the event sources that "
        "authorize it. NAMED IN F-3.4 AS A CANDIDATE TO EVALUATE.",
        tables=("event_sources",),
        verbs=(
            "forge_commit",
            "forge_pull_request",
            "forge_branch",
            "registered_event_source",
            "paused_event_source",
            "resumed_event_source",
            "deleted_event_source",
        ),
        routes=("/forge", "/event-sources"),
        counts_imported=True,
    ),
    Subsystem(
        "Icarus dispatch",
        "Outbound dispatch to an external executor, and its signed callbacks.",
        tables=("icarus_dispatches",),
        verbs=(
            "dispatch_requested",
            "dispatch_accepted",
            "dispatch_completed",
            "dispatch_evidence_recorded",
            "dispatch_undeliverable",
            "dispatch_policy_digest_mismatch",
        ),
        routes=("/dispatches", "/callbacks"),
    ),
    Subsystem(
        "answerability ledger",
        "The can-this-be-answered ledger and its web surface. NAMED IN F-3.4 AS A "
        "CANDIDATE TO EVALUATE.",
        tables=(),
        verbs=(),
        routes=("/admin/answerability",),
        read_only=True,
        notes="Computed from existing data on read; owns no table and writes no "
        "verb, so this script cannot see it at all. Its use has to be judged from "
        "whether anyone opens the page.",
    ),
    Subsystem(
        "workspace search",
        "Full-text search across issues, pages and comments (FTS5).",
        tables=("search_index",),
        verbs=(),
        routes=("/search", "/find"),
        read_only=True,
        notes="The index is maintained on every write, so its size tracks the "
        "workspace, not search usage.",
    ),
    Subsystem(
        "playbooks / workflows",
        "Playbook definitions and nested checklists.",
        tables=(),
        verbs=(),
        routes=("/workflows",),
        read_only=True,
        notes="Writes no activity verb of its own — playbook progress is stored "
        "on the page, so this script cannot see it. Judge by whether playbook "
        "pages are being advanced.",
    ),
    Subsystem(
        "desk / cursors",
        "The desk orientation read and per-agent cursors.",
        tables=("agent_cursors",),
        verbs=(),
        routes=("/desk",),
    ),
    Subsystem(
        "delegation inbox",
        "Delegating an issue to another user and the receiving inbox.",
        tables=(),
        verbs=("delegated", "delegation_declined"),
        routes=("/delegations", "/inbox"),
    ),
    Subsystem(
        "portability (export/import)",
        "Bundle export and manifest-driven import.",
        tables=(),
        verbs=(),
        routes=(),
        read_only=True,
        notes="An import stamps `imported_at` on the rows it lands rather than "
        "writing a verb of its own, and export writes nothing at all. Count rows "
        "WHERE imported_at IS NOT NULL to see whether anything was ever imported; "
        "exports are invisible.",
    ),
    Subsystem(
        "recovery (backup/restore)",
        "Backup bundles, restore drills, the Linux-only publication path.",
        tables=(),
        verbs=(),
        routes=(),
        read_only=True,
        notes="CLI-only (athena-backup / athena-doctor). Invisible to this script; "
        "judge it by whether drills are being run, not by database contents.",
    ),
    Subsystem(
        "attachments",
        "Uploaded blobs and their target-gated download route.",
        tables=("attachments",),
        verbs=("added_attachment", "removed_attachment"),
        routes=("/attachments",),
    ),
    Subsystem(
        "notifications / watches",
        "Watching a target and the per-user inbox it feeds.",
        tables=("notifications", "watches"),
        verbs=(),
        routes=("/notifications", "/watches"),
    ),
    Subsystem(
        "OIDC login",
        "SSO login, off unless all four connection settings are set.",
        tables=("oidc_identities", "oidc_login_states"),
        verbs=(),
        routes=("/auth",),
    ),
)


def _connect(path: Path) -> sqlite3.Connection:
    """Open read-only, without missing what a running server wrote last.

    While a server has a connection open, its newest commits can be in the `-wal`
    file beside the database, and `immutable=1` ignores that file: the report would
    be out of date and not say so. So a database with commits waiting there is opened as an ordinary reader,
    which never blocks the server's writes. Any other is opened immutable, which
    takes no lock and writes nothing beside it."""
    wal = path.with_name(path.name + "-wal")
    pending = wal.is_file() and wal.stat().st_size > 0
    mode = "mode=ro" if pending else "immutable=1"
    conn = sqlite3.connect(f"{path.absolute().as_uri()}?{mode}", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _existing_tables(conn: sqlite3.Connection) -> set[str]:
    return {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
        )
    }


def _rows(conn: sqlite3.Connection, table: str) -> int:
    # Table names come from the frozen map above, never from input.
    return int(conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"])


def _verb_evidence(
    conn: sqlite3.Connection, subsystem: Subsystem
) -> tuple[int, str | None]:
    """How many events carry this subsystem's verbs, and when the last one landed.

    `imported_at IS NULL` normally excludes foreign history: an imported bundle
    carries another deployment's events, and counting those would credit this one
    with work it never did. `counts_imported` lifts that for subsystems whose
    events are imported by design — see the field's own note.
    """
    verbs = subsystem.verbs
    if not verbs:
        return 0, None
    placeholders = ",".join("?" * len(verbs))
    imported_clause = "" if subsystem.counts_imported else " AND imported_at IS NULL"
    row = conn.execute(
        f"SELECT COUNT(*) AS n, MAX(created_at) AS last FROM activity "
        f"WHERE verb IN ({placeholders}){imported_clause}",
        verbs,
    ).fetchone()
    return int(row["n"]), row["last"]


@dataclass
class Finding:
    subsystem: Subsystem
    table_rows: dict[str, int]
    missing_tables: tuple[str, ...]
    verb_events: int
    last_seen: str | None

    @property
    def total_rows(self) -> int:
        return sum(self.table_rows.values())

    @property
    def dated(self) -> str:
        """What to print in the "last seen" column.

        Only a subsystem that writes VERBS can be dated — a row count has no
        timestamp. Printing "never" for a subsystem that simply has no verbs would
        read as "nobody has ever used this", which for the activity trail (46 rows
        and counting) is precisely backwards.
        """
        if self.last_seen:
            return self.last_seen
        if not self.subsystem.verbs:
            return "— (no dated verbs)"
        return "never"

    @property
    def measurable(self) -> bool:
        return not self.subsystem.read_only and bool(
            self.subsystem.tables or self.subsystem.verbs
        )

    @property
    def evidence(self) -> str:
        if not self.measurable:
            return "n/a — leaves no trace"
        parts = []
        if self.subsystem.tables:
            parts.append(f"{self.total_rows} rows")
        if self.subsystem.verbs:
            parts.append(f"{self.verb_events} events")
        return ", ".join(parts) or "n/a"


def collect(conn: sqlite3.Connection) -> list[Finding]:
    present = _existing_tables(conn)
    findings = []
    for subsystem in SUBSYSTEMS:
        counts, missing = {}, []
        for table in subsystem.tables:
            if table in present:
                counts[table] = _rows(conn, table)
            else:
                missing.append(table)
        events, last = _verb_evidence(conn, subsystem)
        findings.append(Finding(subsystem, counts, tuple(missing), events, last))
    return findings


def _print_plain(findings: list[Finding], path: Path) -> None:
    print(f"Prune evidence from {path}\n")
    width = max(len(f.subsystem.name) for f in findings)
    for finding in findings:
        print(
            f"  {finding.subsystem.name:<{width}}  {finding.evidence:<22} "
            f"last: {finding.dated}"
        )
        if finding.missing_tables:
            print(
                f"  {'':<{width}}  (tables absent from this database: "
                f"{', '.join(finding.missing_tables)})"
            )
    print(
        "\nZero is not proof of disuse, and `n/a` is not zero — read the module "
        "docstring before cutting anything on the strength of this table."
    )


def _print_markdown(findings: list[Finding], path: Path) -> None:
    print(f"<!-- generated by scripts/prune_evidence.py from {path.name} -->")
    print("| subsystem | surface | evidence of use | last seen | verdict |")
    print("|---|---|---|---|---|")
    for finding in findings:
        sub = finding.subsystem
        surface = ", ".join(f"`{r}`" for r in sub.routes) or "—"
        last = "**never**" if finding.dated == "never" else finding.dated
        print(
            f"| **{sub.name}** | {surface} | {finding.evidence} | {last} | _(unset)_ |"
        )


# --- the board report (--board) -------------------------------------------------

#: The rules below are Athena's own, restated because this script runs without
#: Athena installed. tests/test_board_report.py holds each to the original.
ANSWER_VERBS = ("commented", "changed_status", "assigned", "unassigned", "claimed")
AUTOMATION_EMAIL = "automation@athena.system"
USAGE_MARKER = "reported_usage_v1 "
COMPLETION_MARKER = "; reported_completion_v1 "
#: Failures the trail records as an event on the issue.
FAILURE_VERBS = {
    "lease_lapsed": "claim lapsed",
    "no_progress": "renewed with no progress",
    "holder_budget_exhausted": "ran out of budget",
    "overrode_blocked_issue_close": "blocked close overridden",
}
REOPENED = "reopened after done"
DENIED = "approval denied"
UNANSWERED = "run control never answered"
FAILURES = (*FAILURE_VERBS.values(), REOPENED, DENIED, UNANSWERED)

#: The lines docs/plans/BOARD_SPEC.md drew before the board was read.
MEDIAN_WAIT_LINE = 24.0  # hours: a median wait over this
LATE_AFTER = 7 * 24.0  # hours: an answer later than this is late
LATE_LINE = 0.25  # this share late, or more
FAILURE_LINE = 1.0  # per 100 claims, or more
USAGE_LINE = 0.5  # below this share of claims, no cost is stated

#: A completion its own completer closes within this many hours was closed with
#: it, not left open for anyone: closing is a second event of the same step.
CLOSED_WITH_IT = 1 / 60

#: How many months the report shows beside the total.
MONTHS_SHOWN = 5
BOARD_TABLES = (
    "activity",
    "approval_requests",
    "issue_claim_handoffs",
    "issue_lifecycle_facts",
    "issues",
    "run_controls",
    "users",
)
_GENERATION = re.compile(r"generation ([0-9a-f]{32})")
_CURRENCY = re.compile(r"[A-Z]{3}")


class BoardUnreadable(Exception):
    """This database cannot answer the board report's questions."""


@dataclass
class Waits:
    """Work handed to someone else, and how long each handover waited.

    A wait still open, or one its own author ended by taking the work back or
    closing it, says only that no answer had come by then. Leaving those out would
    make the waits look shorter than they are, so they stay in the estimate as
    what they are: the Kaplan-Meier estimate of the share still unanswered."""

    answered: list[float] = field(default_factory=list)
    withdrawn: list[float] = field(default_factory=list)
    open: list[float] = field(default_factory=list)
    by_person: int = 0

    @property
    def total(self) -> int:
        return len(self.answered) + len(self.withdrawn) + len(self.open)

    def _steps(self) -> Iterable[tuple[float, float]]:
        """(hours, share still unanswered from then on), at each answer's time."""
        ended = sorted([*self.answered, *self.withdrawn, *self.open])
        share = 1.0
        for hours, answers in sorted(Counter(self.answered).items()):
            at_risk = len(ended) - bisect_left(ended, hours)
            share *= 1 - answers / at_risk
            yield hours, share

    def unanswered_after(self, hours: float) -> float | None:
        """The share still unanswered at ``hours``, or None when nothing was
        watched that long and it cannot be said."""
        share = 1.0
        for at, left in self._steps():
            if at > hours:
                break
            share = left
        watched = max([*self.answered, *self.withdrawn, *self.open], default=0.0)
        return share if share == 0 or watched >= hours else None

    def answered_within(self, quantile: float) -> float | None:
        """Hours by which ``quantile`` of them had an answer; None if never."""
        for at, left in self._steps():
            if left <= 1 - quantile + 1e-9:
                return at
        return None

    @property
    def slow(self) -> bool:
        share = self.unanswered_after(MEDIAN_WAIT_LINE)
        return share is not None and share > 0.5

    @property
    def late(self) -> bool:
        share = self.unanswered_after(LATE_AFTER)
        return share is not None and share >= LATE_LINE


@dataclass
class Board:
    """One column of the report: the issues filed in one month, or all of them."""

    issues: int = 0
    done: int = 0
    open: int = 0
    claims: int = 0
    claims_with_usage: int = 0
    person_acts: int = 0
    questions: Waits = field(default_factory=Waits)
    completions: Waits = field(default_factory=Waits)
    failures: Counter = field(default_factory=Counter)

    def per_hundred_claims(self, failure: str) -> float | None:
        return 100 * self.failures[failure] / self.claims if self.claims else None


@dataclass
class BoardReport:
    as_of: str
    total: Board
    months: dict[str, Board]
    costs: dict[str, float]


def _hours(start: str, end: str) -> float:
    gap = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    return max(0.0, gap.total_seconds() / 3600)


def _reported_usage(event: sqlite3.Row) -> tuple[str | None, dict] | None:
    """The run and the usage a native event reports, or None when it reports none."""
    marker = USAGE_MARKER if event["verb"] == "usage_reported" else COMPLETION_MARKER
    _head, found, payload = event["detail"].partition(marker)
    if not found:
        return None
    try:
        raw = json.loads(payload)
    except ValueError:
        return None
    usage = raw.get("usage") if isinstance(raw, dict) else None
    if not isinstance(usage, dict):
        return None
    run = raw.get("run_id") if event["verb"] == "usage_reported" else event["run_id"]
    return run, usage


def _read_waits(
    events: list[sqlite3.Row],
    boards: tuple[Board, ...],
    *,
    questions: set[int],
    closed_by: dict[int, bool],
    people: set[int],
    automation: set[int],
    as_of: str,
) -> None:
    """Follow one issue's events, oldest first, from each handover to its end.

    A question (a claim yielded for input) and a completion that leaves the issue
    open both hand it to someone else. Another account's act in ANSWER_VERBS answers either, which is
    the rule that offers the work again. Automation never answers."""
    waiting: tuple[sqlite3.Row, bool] | None = None

    def end(kind: str, stamp: str, person: bool = False) -> None:
        nonlocal waiting
        assert waiting is not None
        start, is_question = waiting
        for board in boards:
            waits = board.questions if is_question else board.completions
            getattr(waits, kind).append(_hours(start["created_at"], stamp))
            waits.by_person += int(person)
        waiting = None

    done = False
    for event in events:
        verb, actor = event["verb"], event["actor_id"]
        if waiting is not None:
            other = actor != waiting[0]["actor_id"] and actor not in automation
            if other and verb in ANSWER_VERBS:
                end("answered", event["created_at"], person=actor in people)
            elif closed_by.get(event["id"]) is True:
                start, is_question = waiting
                gap = _hours(start["created_at"], event["created_at"])
                if is_question or gap > CLOSED_WITH_IT:
                    end("withdrawn", event["created_at"])
                else:
                    waiting = None
            elif verb in ("claimed", "claim_completed", "claim_yielded", "archived"):
                end("withdrawn", event["created_at"])
        done = closed_by.get(event["id"], done)
        if event["id"] in questions:
            waiting = (event, True)
        elif verb == "claim_completed" and not done:
            waiting = (event, False)
    if waiting is not None:
        end("open", as_of)


def read_board(conn: sqlite3.Connection) -> BoardReport:
    """Measure the board. Only native events count: an imported row is another
    deployment's history."""
    present = _existing_tables(conn)
    missing = [name for name in BOARD_TABLES if name not in present]
    fields = {row["name"] for row in conn.execute("PRAGMA table_info(issues)")}
    if "status_closed" not in fields:
        missing.append("issues.status_closed")
    if missing:
        raise BoardUnreadable(
            f"this database has no {', '.join(missing)}. It is older than this "
            "script: run athena-doctor --migrate on a copy, then read the copy"
        )
    as_of = conn.execute(
        "SELECT MAX(created_at) FROM activity WHERE imported_at IS NULL"
    ).fetchone()[0]
    if as_of is None:
        raise BoardUnreadable("this database has no recorded work of its own")
    users = conn.execute("SELECT id, email, is_agent FROM users").fetchall()
    people = {row["id"] for row in users if not row["is_agent"]}
    automation = {
        row["id"]
        for row in users
        if row["is_agent"] and row["email"] == AUTOMATION_EMAIL
    }
    questions = {
        row[0]
        for row in conn.execute(
            "SELECT yield_event_id FROM issue_claim_handoffs WHERE reason = 'needs_input'"
        )
    }
    reversals = {
        row[0]
        for row in conn.execute(
            "SELECT id FROM activity WHERE reverses_event_id IS NOT NULL"
        )
    }
    closed_by: dict[int, bool] = {}
    reopened: set[int] = set()
    for row in conn.execute(
        "SELECT event_id, before_category, after_category FROM issue_lifecycle_facts"
    ):
        closed_by[row["event_id"]] = row["after_category"] == "done"
        if (
            row["before_category"] == "done"
            and row["after_category"] != "done"
            and row["event_id"] not in reversals
        ):
            reopened.add(row["event_id"])

    total, months = Board(), defaultdict(Board)
    columns: dict[int, tuple[Board, ...]] = {}
    for row in conn.execute(
        "SELECT id, status_closed, created_at, archived_at FROM issues"
    ):
        columns[row["id"]] = (total, months[row["created_at"][:7]])
        finished = bool(row["status_closed"])
        for board in columns[row["id"]]:
            board.issues += 1
            board.done += int(finished)
            board.open += int(not finished and row["archived_at"] is None)

    trails: dict[int, list[sqlite3.Row]] = defaultdict(list)
    runs_with_usage: set[tuple[int, str]] = set()
    generations_with_usage: set[str] = set()
    costs: dict[str, float] = defaultdict(float)
    for event in conn.execute(
        "SELECT id, actor_id, verb, target_kind, target_id, detail, created_at, run_id "
        "FROM activity WHERE imported_at IS NULL "
        "AND (target_kind = 'issue' OR verb = 'usage_reported') ORDER BY id"
    ):
        if event["target_kind"] == "issue" and event["target_id"] in columns:
            trails[event["target_id"]].append(event)
        if event["verb"] not in ("usage_reported", "claim_completed"):
            continue
        reported = _reported_usage(event)
        if reported is None:
            continue
        run, usage = reported
        if run:
            runs_with_usage.add((event["actor_id"], run))
        generation = _GENERATION.match(event["detail"])
        if generation:
            generations_with_usage.add(generation[1])
        cost, currency = usage.get("estimated_cost"), str(usage.get("currency"))
        if isinstance(cost, (int, float)) and _CURRENCY.fullmatch(currency):
            costs[currency] += cost

    for issue_id, events in trails.items():
        boards = columns[issue_id]
        for event in events:
            generation = _GENERATION.match(event["detail"])
            claimed = event["verb"] == "claimed"
            metered = claimed and (
                (event["actor_id"], event["run_id"]) in runs_with_usage
                or (generation is not None and generation[1] in generations_with_usage)
            )
            failure = FAILURE_VERBS.get(event["verb"])
            if event["id"] in reopened:
                failure = REOPENED
            for board in boards:
                board.claims += int(claimed)
                board.claims_with_usage += int(metered)
                board.person_acts += int(event["actor_id"] in people)
                if failure:
                    board.failures[failure] += 1
        _read_waits(
            events,
            boards,
            questions=questions,
            closed_by=closed_by,
            people=people,
            automation=automation,
            as_of=as_of,
        )

    # Neither row is always about an issue, so each is counted in its own month.
    for failure, query, params in (
        (
            DENIED,
            "SELECT created_at FROM approval_requests WHERE state = 'rejected'",
            (),
        ),
        (
            UNANSWERED,
            "SELECT created_at FROM run_controls "
            "WHERE settled_at IS NULL AND expires_at <= ?",
            (as_of,),
        ),
    ):
        for row in conn.execute(query, params):
            total.failures[failure] += 1
            months[row["created_at"][:7]].failures[failure] += 1
    return BoardReport(as_of, total, dict(sorted(months.items())), dict(costs))


def _duration(hours: float | None) -> str:
    if hours is None:
        return "not reached"
    if hours < 1:
        return f"{round(hours * 60)}m"
    if hours < 48:
        return f"{hours:.1f}h"
    return f"{hours / 24:.1f}d"


def _wait_rows(
    name: str, pick: Callable[[Board], Waits]
) -> list[tuple[str, Callable[[Board], str]]]:
    def cell(text: Callable[[Waits], str]) -> Callable[[Board], str]:
        return lambda board: text(pick(board)) if pick(board).total else "-"

    def late(waits: Waits) -> str:
        share = waits.unanswered_after(LATE_AFTER)
        return (
            "too early" if share is None else f"{share:.0%}{'*' if waits.late else ''}"
        )

    return [
        (name, lambda board: str(pick(board).total)),
        (
            "  answered (by a person)",
            cell(lambda w: f"{len(w.answered)} ({w.by_person})"),
        ),
        ("  taken back or closed unanswered", cell(lambda w: str(len(w.withdrawn)))),
        ("  still waiting", cell(lambda w: str(len(w.open)))),
        (
            "  half answered within",
            cell(lambda w: _duration(w.answered_within(0.5)) + ("*" if w.slow else "")),
        ),
        (
            "  9 in 10 answered within",
            cell(lambda w: _duration(w.answered_within(0.9))),
        ),
        ("  unanswered after 7 days", cell(late)),
    ]


def _failure_cell(failure: str) -> Callable[[Board], str]:
    def cell(board: Board) -> str:
        count, rate = board.failures[failure], board.per_hundred_claims(failure)
        if rate is None:
            return str(count) if count else "-"
        return f"{count} ({rate:.1f}){'*' if rate >= FAILURE_LINE else ''}"

    return cell


def print_board(report: BoardReport) -> None:
    """The report: counts and durations, and nothing that names anything."""
    shown = list(report.months)[-MONTHS_SHOWN:]
    boards = [*(report.months[month] for month in shown), report.total]
    rows: list[tuple[str, Callable[[Board], str]]] = [
        ("issues filed", lambda b: str(b.issues)),
        ("  still open", lambda b: str(b.open)),
        ("claims", lambda b: str(b.claims)),
        *_wait_rows("questions asked", lambda b: b.questions),
        *_wait_rows("completions left open", lambda b: b.completions),
        *((f"failed: {name}", _failure_cell(name)) for name in FAILURES),
        (
            "a person's acts per finished issue",
            lambda b: f"{b.person_acts / b.done:.1f}" if b.done else "-",
        ),
        (
            "claims whose run reported usage",
            lambda b: f"{b.claims_with_usage / b.claims:.0%}" if b.claims else "-",
        ),
    ]
    print(f"Board report as of {report.as_of} UTC, by the month each issue was filed\n")
    table = [["", *shown, "all"], *([name, *map(cell, boards)] for name, cell in rows)]
    widths = [max(len(line[n]) for line in table) for n in range(len(table[0]))]
    for line in table:
        cells = [
            text.rjust(width) for text, width in zip(line[1:], widths[1:], strict=True)
        ]
        print("  ".join([line[0].ljust(widths[0]), *cells]).rstrip())
    earlier = len(report.months) - len(shown)
    if earlier:
        print(f"\n{earlier} earlier months are in `all` only.")

    total = report.total
    metered = total.claims_with_usage / total.claims if total.claims else 0.0
    print()
    if metered < USAGE_LINE or not total.done or not report.costs:
        print("Cost: not stated. Too few claims reported what they used.")
    else:
        stated = ", ".join(
            f"{currency} {cost / total.done:.2f}"
            for currency, cost in sorted(report.costs.items())
        )
        print(f"Cost: {stated} reported per finished issue.")
    print(
        f"""
* crosses a line in docs/plans/BOARD_SPEC.md: half unanswered after
  {MEDIAN_WAIT_LINE:.0f} hours, {LATE_LINE:.0%} or more unanswered after 7 days, or a failure in {FAILURE_LINE:.0f} claim
  in 100 or more (failures print as: count (per 100 claims)).
A wait still open counts as unanswered so far, so the waits are not only those
that ended. Denied approvals and unanswered controls are counted in the month
they were made. A lapse is counted when Athena recorded it. A failure a guard
prevented is not here: refusals are only in the request log (--log)."""
    )


#: One request line (athena/request_log.py), wherever the logger's prefix ends.
_REQUEST = re.compile(
    r"request id=\S+ actor=(?P<actor>\S+) tool=(?P<tool>\S+) method=\S+ "
    r"route=\S+ status=(?P<status>\S+) code=(?P<code>\S+) ms="
)
#: The profiles whose unused tools the report names: the agent sets and the
#: operator's.
_PROFILES = ("seat", "seat+knowledge", "conductor", "operator")


@dataclass
class ToolUse:
    calls: int = 0
    refused: int = 0
    accounts: set[str] = field(default_factory=set)


@dataclass
class LogEvidence:
    lines: int = 0
    tools: dict[str, ToolUse] = field(default_factory=lambda: defaultdict(ToolUse))
    unlabelled: int = 0
    refusals: Counter = field(default_factory=Counter)
    accounts: Counter = field(default_factory=Counter)


def read_logs(paths: list[Path]) -> LogEvidence:
    """Tally every request line in ``paths``. Other lines are ignored."""
    evidence = LogEvidence()
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                found = _REQUEST.search(line)
                if found is None:
                    continue
                evidence.lines += 1
                actor, tool = found["actor"], found["tool"]
                status, code = found["status"], found["code"]
                refused = status.isdigit() and int(status) >= 400
                if actor != "-":
                    evidence.accounts[actor] += 1
                if refused:
                    evidence.refusals[code] += 1
                if tool == "-":
                    evidence.unlabelled += 1
                    continue
                use = evidence.tools[tool]
                use.calls += 1
                use.refused += int(refused)
                if actor != "-":
                    use.accounts.add(actor)
    return evidence


def _profiles() -> dict[str, tuple[str, ...]]:
    """Each profile's tools, read from athena-mcp itself, or nothing when Athena
    is not installed here: the rest of the report needs only the standard
    library. Imported only here, so ``--help`` and the database report do not
    pay for it."""
    try:
        from athena.mcp import server
    except ImportError:
        return {}
    return {name: tuple(server.PROFILES[name]) for name in _PROFILES}


def _names(conn: sqlite3.Connection | None, ids: list[str]) -> dict[str, str]:
    if conn is None:
        return {}
    named = {}
    for account in ids:
        if not account.isdigit():
            continue
        row = conn.execute(
            "SELECT name, is_agent FROM users WHERE id = ?", (int(account),)
        ).fetchone()
        if row is not None:
            named[account] = f"{row[0]} ({'agent' if row[1] else 'person'})"
    return named


def print_log_evidence(
    evidence: LogEvidence,
    profiles: dict[str, tuple[str, ...]],
    conn: sqlite3.Connection | None = None,
) -> None:
    print(
        f"\nRequest log: {evidence.lines} requests, "
        f"{evidence.lines - evidence.unlabelled} sent by a named tool\n"
    )
    if evidence.tools:
        width = max(len(name) for name in evidence.tools)
        print("  Calls by tool (calls, refused, accounts):")
        for name, use in sorted(
            evidence.tools.items(), key=lambda item: (-item[1].calls, item[0])
        ):
            print(
                f"    {name:<{width}}  {use.calls:>6}  {use.refused:>5}  "
                f"{len(use.accounts):>3}"
            )
    called = set(evidence.tools)
    print()
    if not profiles:
        print(
            "  (Athena is not installed here, so the profiles' uncalled tools are left out.)"
        )
    for profile, tools in profiles.items():
        unused = [tool for tool in tools if tool not in called]
        print(
            f"  {profile}: {len(tools) - len(unused)} of {len(tools)} tools "
            f"called; never called: {', '.join(unused) or 'none'}"
        )
    if evidence.refusals:
        print(
            "\n  Refusals by code: "
            + ", ".join(f"{code} {n}" for code, n in evidence.refusals.most_common())
        )
    names = _names(conn, list(evidence.accounts))
    if evidence.accounts:
        print(
            "  Requests by account: "
            + ", ".join(
                f"{names.get(account, 'account ' + account)} {n}"
                for account, n in evidence.accounts.most_common()
            )
        )
    print(
        "\n  A tool nobody called is a candidate, not a verdict: weigh how long "
        "the log covers and what work it saw."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prune_evidence.py",
        description="Collect usage evidence for docs/PRUNE_LEDGER.md (read-only).",
    )
    parser.add_argument("database", type=Path, help="path to an Athena SQLite database")
    shape = parser.add_mutually_exclusive_group()
    shape.add_argument(
        "--markdown",
        action="store_true",
        help="emit the ledger's evidence table instead of a plain report",
    )
    shape.add_argument(
        "--board",
        action="store_true",
        help="report where work waited and what failed, in counts and durations only",
    )
    parser.add_argument(
        "--log",
        type=Path,
        action="append",
        default=[],
        help="an athena-serve log to tally tool calls from (repeatable)",
    )
    args = parser.parse_args(argv)

    if not args.database.is_file():
        print(f"prune_evidence: no such database: {args.database}", file=sys.stderr)
        return 1
    for log in args.log:
        if not log.is_file():
            print(f"prune_evidence: no such log: {log}", file=sys.stderr)
            return 1
    conn = _connect(args.database)
    try:
        if args.board:
            print_board(read_board(conn))
        elif args.markdown:
            _print_markdown(collect(conn), args.database)
        else:
            _print_plain(collect(conn), args.database)
        if args.log:
            # The board report names nobody, so its log section has no names either.
            names = None if args.board else conn
            print_log_evidence(read_logs(args.log), _profiles(), names)
    except BoardUnreadable as unreadable:
        print(f"prune_evidence: {unreadable}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
