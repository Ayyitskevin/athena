"""No runtime function grows more complex than it is, and no new one starts complex.

WHY: 3,400 functions have a median of 15 lines, and a handful hold too much:
the app factory, the HTTP middleware, the issue update, the completion of a
claim (docs/plans/reports/repo-review-2026-12-08.md, D1). Nothing measured
it, so nothing stopped the next branch being added to the largest of them.

``tests/complexity_ceilings.toml`` records every function under ``src`` whose
McCabe complexity, as ruff counts it, is over ``limit``. A function not listed
may not pass the limit. A listed one may not pass its number, and when a split
brings it down the number comes down with it, so the ceiling only goes down.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

REPO = Path(__file__).resolve().parent.parent
LEDGER = Path(__file__).with_name("complexity_ceilings.toml")
_MESSAGE = re.compile(r"`(?P<name>.+?)` is too complex \((?P<measured>\d+) > \d+\)")


def measured(limit: int, root: Path = REPO) -> dict[str, int]:
    """``path::function`` to complexity, for every function over ``limit``."""
    ran = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "src",
            "--isolated",
            "--select",
            "C901",
            "--config",
            f"lint.mccabe.max-complexity={limit}",
            "--output-format",
            "json",
            "--no-cache",
            "--exit-zero",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    found: dict[str, int] = {}
    for finding in json.loads(ran.stdout):
        match = _MESSAGE.search(finding["message"])
        assert match, finding["message"]
        path = Path(finding["filename"]).resolve().relative_to(root.resolve())
        key = f"{path.as_posix()}::{match['name']}"
        # Two functions of one name in one file share a ceiling: the larger.
        found[key] = max(found.get(key, 0), int(match["measured"]))
    return found


def differences(now: dict[str, int], recorded: dict[str, int], limit: int) -> list[str]:
    said = []
    for key in sorted(set(now) | set(recorded)):
        have, allowed = now.get(key), recorded.get(key)
        if allowed is None:
            said.append(
                f"{key} has complexity {have}, over the limit of {limit} for a "
                "function not listed. Split it before it lands."
            )
        elif have is None:
            said.append(f"{key} is at or under {limit} now, or gone. Remove its line.")
        elif have > allowed:
            said.append(
                f"{key} has complexity {have}; its ceiling is {allowed}. Take "
                "the new branch out to a function of its own."
            )
        elif have < allowed:
            said.append(f"{key} is down to {have}. Lower its ceiling from {allowed}.")
    return said


def test_every_complex_function_is_at_its_recorded_ceiling():
    ledger = tomllib.loads(LEDGER.read_text())
    limit, recorded = ledger["limit"], ledger["functions"]
    assert list(recorded) == sorted(recorded), "keep the functions in order"
    assert all(number > limit for number in recorded.values())
    assert differences(measured(limit), recorded, limit) == []


def test_each_kind_of_difference_says_what_to_do():
    said = differences(
        {"a.py::grew": 31, "a.py::new": 22, "a.py::split": 21},
        {"a.py::grew": 30, "a.py::split": 40, "a.py::gone": 25},
        20,
    )
    assert said == [
        "a.py::gone is at or under 20 now, or gone. Remove its line.",
        "a.py::grew has complexity 31; its ceiling is 30. Take the new branch "
        "out to a function of its own.",
        "a.py::new has complexity 22, over the limit of 20 for a function not "
        "listed. Split it before it lands.",
        "a.py::split is down to 21. Lower its ceiling from 40.",
    ]


def test_the_measure_sees_a_branch_added(tmp_path):
    source = tmp_path / "src" / "pkg"
    source.mkdir(parents=True)
    arms = "".join(f"    if x == {n}:\n        return {n}\n" for n in range(6))
    (source / "m.py").write_text(
        f"def flat(x):\n    return x\n\n\ndef tall(x):\n{arms}"
    )
    assert measured(3, tmp_path) == {"src/pkg/m.py::tall": 7}
    assert measured(7, tmp_path) == {}
