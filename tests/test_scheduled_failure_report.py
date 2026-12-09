"""A failed scheduled run opens an issue, and the pins are audited every day.

WHY (Z13, Z14 of docs/plans/reports/repo-review-2026-12-08.md): a failed push
or pull request shows where its author looks. A failed scheduled run showed
nowhere, and two went a week unseen. Separately, an advisory against a pinned
dependency was found only when it turned an unrelated pull request red.

``scripts/report_scheduled_failure.py`` opens one issue per workflow and adds to
it while it stays open. Two workflows use it: ``Report scheduled failure``
watches the scheduled workflows, and ``Pins`` runs CI's own audit steps daily.
GitHub runs neither here, so these tests hold the script's behaviour against a
recorded conversation and the workflows' shape against the files.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tomllib

from packaging.specifiers import SpecifierSet
import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
SCRIPT = REPO / "scripts" / "report_scheduled_failure.py"


def _script():
    spec = importlib.util.spec_from_file_location("report_scheduled_failure", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


class _GitHub:
    """The three calls the script makes, answered from a list of open issues."""

    def __init__(self, open_issues: list[dict]):
        self.open_issues = open_issues
        self.sent: list[tuple[str, str, dict | None]] = []

    def __call__(self, method: str, url: str, body: dict | None) -> object:
        self.sent.append((method, url, body))
        if method == "GET":
            return self.open_issues
        if url.endswith("/issues"):
            return {"number": 77}
        return {"id": 1}


RUN = "https://github.com/o/r/actions/runs/9"


def test_the_first_failure_opens_an_issue_named_for_the_workflow():
    script = _script()
    github = _GitHub([{"number": 3, "title": "Something else"}])
    assert script.report("o/r", "CI", RUN, github, api="https://api") == "opened #77"
    method, url, body = github.sent[-1]
    assert (method, url) == ("POST", "https://api/repos/o/r/issues")
    assert body["title"] == "Scheduled run failed: CI"
    assert RUN in body["body"] and "Close this issue" in body["body"]


def test_a_later_failure_adds_to_the_open_issue_and_opens_no_second_one():
    script = _script()
    github = _GitHub(
        [
            # A pull request titled alike is not the issue.
            {"number": 4, "title": "Scheduled run failed: CI", "pull_request": {}},
            # Another workflow's issue is not this one's.
            {"number": 5, "title": "Scheduled run failed: Pins"},
            {"number": 6, "title": "Scheduled run failed: CI"},
        ]
    )
    assert script.report("o/r", "CI", RUN, github, api="https://api") == (
        "commented on #6"
    )
    assert [(method, url) for method, url, _ in github.sent] == [
        ("GET", "https://api/repos/o/r/issues?state=open&per_page=100"),
        ("POST", "https://api/repos/o/r/issues/6/comments"),
    ]
    assert RUN in github.sent[-1][2]["body"]


def test_without_a_token_it_says_so_and_sends_nothing(monkeypatch, capsys):
    script = _script()
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    args = ["--repo", "o/r", "--workflow", "CI", "--run-url", RUN]
    assert script.main(args) == 2
    assert "GITHUB_TOKEN is not set" in capsys.readouterr().err


def test_a_refused_request_is_reported_not_raised(monkeypatch, capsys):
    script = _script()

    def refused(token):
        def send(method, url, body):
            raise OSError("403 Forbidden")

        return send

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(script, "_github", refused)
    assert script.main(["--repo", "o/r", "--workflow", "CI", "--run-url", RUN]) == 1
    assert "could not report the failure: 403 Forbidden" in capsys.readouterr().err


# --- the workflow that reports ------------------------------------------------


def test_every_scheduled_workflow_is_watched_by_its_own_name():
    """A workflow with a schedule that the reporter does not name fails
    quietly again. PyYAML reads the key ``on`` as True."""
    scheduled = set()
    for path in WORKFLOWS.glob("*.yml"):
        workflow = yaml.safe_load(path.read_text())
        if "schedule" in (workflow[True] or {}):
            scheduled.add(workflow["name"])
    assert scheduled, "no workflow runs on a schedule"
    report = _workflow("report-scheduled-failure.yml")
    assert set(report[True]) == {"workflow_run"}
    assert report[True]["workflow_run"]["types"] == ["completed"]
    assert set(report[True]["workflow_run"]["workflows"]) == scheduled


def test_it_acts_only_on_a_scheduled_run_that_failed():
    job = _workflow("report-scheduled-failure.yml")["jobs"]["report"]
    condition = " ".join(job["if"].split())
    assert "github.event.workflow_run.event == 'schedule'" in condition
    assert "github.event.workflow_run.conclusion" in condition
    assert '"failure"' in condition and '"timed_out"' in condition


def test_it_holds_the_only_write_and_takes_the_runs_facts_from_the_environment():
    report = _workflow("report-scheduled-failure.yml")
    assert report["permissions"] == {"contents": "read"}
    job = report["jobs"]["report"]
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    checkout, send = job["steps"]
    assert checkout["with"] == {"persist-credentials": False}
    # An expression pasted into a command line is how a workflow is injected.
    assert "${{" not in send["run"]
    assert set(send["env"]) == {"GITHUB_TOKEN", "FAILED_WORKFLOW", "FAILED_RUN_URL"}
    for flag in ("--repo", "--workflow", "--run-url"):
        assert flag in send["run"]
    # No other workflow may write issues: the watched ones stay read-only.
    for path in WORKFLOWS.glob("*.yml"):
        if path.name == "report-scheduled-failure.yml":
            continue
        assert "issues: write" not in path.read_text(), path.name


# --- the daily audit of the pins ----------------------------------------------


def test_pins_runs_cis_own_audit_steps_every_day_and_writes_nothing():
    pins = _workflow("pins.yml")
    assert set(pins[True]) == {"schedule", "workflow_dispatch"}
    (schedule,) = pins[True]["schedule"]
    minute, hour, day, month, weekday = schedule["cron"].split()
    assert (day, month, weekday) == ("*", "*", "*"), "it runs every day"
    assert minute.isdigit() and hour.isdigit()
    assert pins["permissions"] == {"contents": "read"}
    (job,) = pins["jobs"].values()
    assert "permissions" not in job
    # Word for word the audit CI runs, so the two cannot come to disagree
    # about which pins are checked or how.
    ci_audit = _workflow("ci.yml")["jobs"]["audit"]["steps"]
    assert job["steps"] == ci_audit[: len(job["steps"])]
    names = [step.get("name") for step in job["steps"]]
    assert names[-2:] == [
        "Audit the evidence toolchain",
        "Audit pinned application inputs",
    ]


# --- the daily run on interpreters Athena does not yet support ---------------


def test_newer_python_runs_the_suite_daily_on_versions_the_package_excludes():
    """WHY (Z25): only Python 3.12 was ever run. The suite now runs daily on
    the next two, from the same pinned set, so an incompatibility is known
    when it arrives. It tests; it does not widen what is supported."""
    newer = _workflow("newer-python.yml")
    assert set(newer[True]) == {"schedule", "workflow_dispatch"}
    (schedule,) = newer[True]["schedule"]
    assert schedule["cron"].split()[2:] == ["*", "*", "*"], "it runs every day"
    assert newer["permissions"] == {"contents": "read"}
    (job,) = newer["jobs"].values()
    assert "permissions" not in job
    assert job["strategy"]["fail-fast"] is False
    versions = job["strategy"]["matrix"]["python-version"]
    assert versions == ["3.13", "3.14"]

    # None of them is a version the package accepts. When one becomes
    # supported it leaves this job for CI, with a pinned set of its own.
    requires = tomllib.loads((REPO / "pyproject.toml").read_text())["project"][
        "requires-python"
    ]
    accepted = SpecifierSet(requires)
    assert not [version for version in versions if accepted.contains(version)]

    # The install is CI's, step for step, on the pinned set CI uses.
    ci = {
        step["name"]: step
        for step in _workflow("ci.yml")["jobs"]["coverage"]["steps"]
        if "name" in step
    }
    steps = {step["name"]: step for step in job["steps"] if "name" in step}
    for shared in (
        "Create isolated test environment",
        "Install hash-verified package installer",
        "Verify pinned dependency set",
    ):
        assert steps[shared] == ci[shared], shared
    install = " ".join(
        steps["Install the pinned set on an interpreter the package excludes"][
            "run"
        ].split()
    )
    assert install == ci["Install test extras (including MCP)"]["run"].replace(
        "pip install ", "pip install --ignore-requires-python "
    )
    # The whole suite but the one file that builds release evidence, which
    # refuses an interpreter the wheel excludes.
    assert steps["Run the suite"]["run"] == (
        ".venv/bin/python -m pytest -q -n 4 --deselect tests/test_wheel_evidence.py"
    )


@pytest.mark.parametrize(
    "name", ["newer-python.yml", "pins.yml", "report-scheduled-failure.yml"]
)
def test_the_new_workflows_take_no_secret_but_the_runs_own_token(name):
    text = (WORKFLOWS / name).read_text()
    assert "secrets." not in text
    assert "pull_request" not in text
