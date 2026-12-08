"""The surface's size is accounted for, and growth says what it earns (B6b).

WHY: the prune ledger's counts were from August (362 routes, 124 tools, 65
tables) against 417, 146 and 73, and nothing made an addition say what it was
for. ``scripts/check_surface_counts.py`` measures the three and fails unless
``scripts/surface_counts.toml`` accounts for each, with ``earns`` on every
addition.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import gate  # noqa: E402


def _checker():
    spec = importlib.util.spec_from_file_location(
        "check_surface_counts", REPO / "scripts" / "check_surface_counts.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["check_surface_counts"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def checker():
    return _checker()


@pytest.fixture(scope="module")
def measured(checker):
    return checker.measure()


BASELINE = """
[baseline]
date = "2026-11-25"
routes = 10
tools = 5
tables = 3
"""


def _ledger(checker, tmp_path, text: str):
    path = tmp_path / "surface_counts.toml"
    path.write_text(BASELINE + text, encoding="utf-8")
    return checker.read_ledger(path)


def test_the_checkout_is_accounted_for(checker, measured):
    assert checker.check(measured, checker.read_ledger(checker.LEDGER)) == []
    assert checker.main([]) == 0


def test_the_counts_measure_what_the_header_says(checker, measured):
    from athena.mcp import server as mcp_server

    assert measured["tools"] == len(mcp_server.declared())
    # Every count is a real size, not a stub.
    assert measured["routes"] > 300 and measured["tables"] > 50


def test_an_unrecorded_addition_fails_and_says_how_to_record_it(checker, tmp_path):
    ledger = _ledger(checker, tmp_path, "")
    problems = checker.check({"routes": 11, "tools": 5, "tables": 3}, ledger)
    assert problems == [
        "routes: measured 11, the ledger accounts for 10; add a [[change]] to "
        "scripts/surface_counts.toml with routes = +1 and `earns`, what the "
        "addition is for"
    ]


def test_an_unrecorded_removal_fails_too(checker, tmp_path):
    ledger = _ledger(checker, tmp_path, "")
    (problem,) = checker.check({"routes": 10, "tools": 4, "tables": 3}, ledger)
    assert problem.startswith("tools: measured 4, the ledger accounts for 5")
    assert "tools = -1" in problem and "earns" not in problem


def test_a_recorded_change_balances_the_counts(checker, tmp_path):
    ledger = _ledger(
        checker,
        tmp_path,
        """
[[change]]
change = "X1"
routes = 2
tables = 1
earns = "the operator can do X without a shell"

[[change]]
change = "X2 prune"
tools = -1
""",
    )
    assert checker.check({"routes": 12, "tools": 4, "tables": 4}, ledger) == []


def test_an_addition_without_earns_fails(checker, tmp_path):
    ledger = _ledger(
        checker, tmp_path, '[[change]]\nchange = "X1"\nroutes = 1\nearns = "  "\n'
    )
    (problem,) = checker.check({"routes": 11, "tools": 5, "tables": 3}, ledger)
    assert problem.startswith("[[change]] 1 (X1) adds to the surface without `earns`")


@pytest.mark.parametrize(
    ("entry", "says"),
    [
        ('routes = 1\nearns = "x"\n', "names no `change`"),
        ('change = "  "\nroutes = 1\nearns = "x"\n', "names no `change`"),
        ('change = "X"\n', "changes no count"),
        ('change = "X"\nroutes = 1\nearns = "x"\nlines = 3\n', "unknown keys: lines"),
        ('change = "X"\nroutes = "1"\nearns = "x"\n', "not an integer"),
    ],
)
def test_a_malformed_change_fails(checker, tmp_path, entry, says):
    ledger = _ledger(checker, tmp_path, "[[change]]\n" + entry)
    problems = checker.check({"routes": 11, "tools": 5, "tables": 3}, ledger)
    assert any(says in problem for problem in problems), problems


def test_a_baseline_missing_a_count_fails(checker, tmp_path):
    path = tmp_path / "surface_counts.toml"
    path.write_text("[baseline]\nroutes = 1\ntools = 1\n", encoding="utf-8")
    problems = checker.check(
        {"routes": 1, "tools": 1, "tables": 1}, checker.read_ledger(path)
    )
    assert problems == ["[baseline] has no integer tables"]


# --- the budget (Z16) ---------------------------------------------------------
#
# WHY: the ledger above makes an addition say what it earns, and every addition
# did. Nothing limited the total: 106,000 lines of Python for one operator
# (docs/plans/reports/repo-review-2026-12-08.md, C1). The budget is a ceiling
# on the runtime's lines of code. A change that would pass it removes as much
# as it adds, and a cut leaves room for later.


def test_the_checkout_is_within_its_budget(checker, measured):
    ledger = checker.read_ledger(checker.LEDGER)
    assert set(ledger.budget) == {"code_lines"}
    assert 0 < measured["code_lines"] <= ledger.budget["code_lines"]
    # A budget far above the measure limits nothing.
    assert ledger.budget["code_lines"] - measured["code_lines"] < 5_000


def test_code_lines_are_lines_of_code(checker, tmp_path):
    """Comments, docstrings and blank lines are free: a budget that counted
    them would be met by deleting the explanation."""
    package = tmp_path / "src" / "athena"
    package.mkdir(parents=True)
    (package / "a.py").write_text(
        '"""A module docstring\n\nof three lines."""\n'
        "\n"
        "# a comment\n"
        "import os  # a trailing comment still has code before it\n"
        "\n"
        "\n"
        "def f(x):\n"
        '    """A docstring."""\n'
        "    return (\n"
        "        x\n"
        "    )\n"
        "\n"
        'TEXT = """a string that is\n'
        'data, not a docstring"""\n'
    )
    (package / "sub").mkdir()
    (package / "sub" / "b.py").write_text("X = 1\nY = 2\n")
    (tmp_path / "src" / "other.py").write_text("Z = 3\n")
    # a.py: the import, the def, three lines of return, two of TEXT.
    assert checker.code_lines(tmp_path) == 7 + 2


def test_growth_past_the_budget_fails_and_says_what_to_do(checker, tmp_path):
    ledger = _ledger(checker, tmp_path, "\n[budget]\ncode_lines = 1000\n")
    counts = {"routes": 10, "tools": 5, "tables": 3}
    assert checker.check({**counts, "code_lines": 1000}, ledger) == []
    (problem,) = checker.check({**counts, "code_lines": 1012}, ledger)
    assert problem == (
        "code_lines: 1012 lines of code under src/athena, 12 over the budget of "
        "1000. Remove as much as this change adds. Raising the budget is the "
        "owner's decision: [budget] in scripts/surface_counts.toml."
    )


def test_a_cut_leaves_room_and_the_budget_does_not_follow_it_down(checker, tmp_path):
    ledger = _ledger(checker, tmp_path, "\n[budget]\ncode_lines = 1000\n")
    counts = {"routes": 10, "tools": 5, "tables": 3}
    assert checker.check({**counts, "code_lines": 400}, ledger) == []


@pytest.mark.parametrize(
    "budget, says",
    [
        ("code_lines = 0", "[budget] code_lines must be a positive integer"),
        ('code_lines = "many"', "[budget] code_lines must be a positive integer"),
        ("code_lines = 9\nroutes = 4", "[budget] has unknown keys: routes"),
    ],
)
def test_a_malformed_budget_fails(checker, tmp_path, budget, says):
    ledger = _ledger(checker, tmp_path, f"\n[budget]\n{budget}\n")
    counts = {"routes": 10, "tools": 5, "tables": 3, "code_lines": 5}
    assert says in checker.check(counts, ledger)


def test_the_receipt_says_how_much_room_is_left(checker, capsys):
    assert checker.main([]) == 0
    out = capsys.readouterr().out
    assert "every change accounted for" in out
    assert "lines of code of a budget of" in out


def test_the_cli_fails_on_a_ledger_that_does_not_balance(checker, tmp_path, capsys):
    path = tmp_path / "surface_counts.toml"
    path.write_text("[baseline]\nroutes = 1\ntools = 1\ntables = 1\n", encoding="utf-8")
    assert checker.main(["--ledger", str(path)]) == 1
    assert "Athena surface counts failed" in capsys.readouterr().out


def test_the_product_gate_and_ci_run_it():
    (stage,) = [stage for stage in gate.STAGES if stage.name == "surface-counts"]
    assert stage.command[1:] == ("scripts/check_surface_counts.py",)
    workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert "run: .venv/bin/python scripts/check_surface_counts.py" in workflow
