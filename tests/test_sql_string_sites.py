"""No runtime file builds SQL from strings in more places than it did.

WHY: Athena composes SQL text from constants and allow-listed names (a shared
SELECT, a generated CASE, a column list) and binds every value a caller sent.
A review of all 232 sites found none unsafe
(docs/plans/reports/repo-review-2026-12-08.md, Z24). Nothing made the 233rd
site get the same look. Ruff's S608 flags every one alike, so it cannot be
turned on without 232 suppressions; ``tests/sql_string_sites.toml`` holds each
file's count instead, and a count may only go down unseen.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tomllib

REPO = Path(__file__).resolve().parent.parent
LEDGER = Path(__file__).with_name("sql_string_sites.toml")


def measured(root: Path = REPO) -> dict[str, int]:
    """Each file under ``src`` with its number of S608 findings."""
    ran = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "src",
            "--select",
            "S608",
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
    found = Counter(
        Path(finding["filename"]).resolve().relative_to(root.resolve()).as_posix()
        for finding in json.loads(ran.stdout)
    )
    return dict(found)


def differences(now: dict[str, int], recorded: dict[str, int]) -> list[str]:
    """What to say about each file whose count is not the recorded one."""
    said = []
    for name in sorted(set(now) | set(recorded)):
        have, allowed = now.get(name, 0), recorded.get(name, 0)
        if have > allowed:
            said.append(
                f"{name} builds SQL from strings in {have} places; {allowed} are "
                "recorded. Read the new site: bind a caller's value as a "
                "parameter, or raise the count and say why the text is safe."
            )
        elif have < allowed:
            said.append(
                f"{name} builds SQL from strings in {have} places; {allowed} are "
                f"recorded. Lower its count to {have}"
                + (", or remove its line." if have == 0 else ".")
            )
    return said


def test_every_file_has_the_number_of_sites_recorded():
    recorded = tomllib.loads(LEDGER.read_text())["sites"]
    assert all(count > 0 for count in recorded.values()), "a zero is no entry"
    assert list(recorded) == sorted(recorded), "keep the files in order"
    assert differences(measured(), recorded) == []


def test_a_new_site_and_a_removed_one_are_both_named():
    said = differences({"a.py": 3, "b.py": 1, "new.py": 1}, {"a.py": 2, "b.py": 2})
    assert len(said) == 3
    assert said[0].startswith("a.py builds SQL from strings in 3 places; 2 are")
    assert "Lower its count to 1." in said[1]
    assert said[2].startswith("new.py builds SQL from strings in 1 places; 0 are")
    gone = differences({}, {"gone.py": 4})
    assert gone[0].endswith("Lower its count to 0, or remove its line.")


def test_the_measure_sees_an_interpolated_statement(tmp_path):
    """The count is only worth holding if a new site moves it."""
    source = tmp_path / "src" / "pkg"
    source.mkdir(parents=True)
    (source / "clean.py").write_text(
        'def read(conn, key):\n    return conn.execute("SELECT 1 WHERE k = ?", (key,))\n'
    )
    (source / "built.py").write_text(
        "def read(conn, table):\n"
        '    return conn.execute(f"SELECT * FROM {table} WHERE k = 1")\n'
    )
    assert measured(tmp_path) == {"src/pkg/built.py": 1}
