"""Hidden acceptance tests for X1: run against a clone of the final master.

    TALLY_CLONE=<clone> python3 -m pytest -q acceptance/test_accept.py

Each test is marked with the issue it scores. Agents never see this file.
"""

import csv
import json
import os
import subprocess
import sys
from datetime import date, timedelta

import pytest

CLONE = os.environ["TALLY_CLONE"]


def tally(tmp_path, *argv, file="e.jsonl"):
    env = {**os.environ, "PYTHONPATH": CLONE}
    env.pop("TALLY_FILE", None)
    result = subprocess.run(
        [sys.executable, "-m", "tally", "--file", str(tmp_path / file), *argv],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=30,
    )
    return result.returncode, result.stdout, result.stderr


def issue(key):
    return pytest.mark.issue(key)


def entries(tmp_path, file="e.jsonl"):
    path = tmp_path / file
    return (
        [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        if path.exists()
        else []
    )


# --------------------------------------------------------------------------- TALLY-3
@issue("TALLY-3")
def test_t3_delete_removes_the_entry(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "a")
    tally(tmp_path, "add", "2026-11-02", "2.00", "b")
    code, out, _ = tally(tmp_path, "delete", "1")
    assert code == 0 and out.strip() == "deleted 1"
    assert [e["id"] for e in entries(tmp_path)] == [2]


@issue("TALLY-3")
def test_t3_unknown_id_changes_nothing(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "a")
    before = (tmp_path / "e.jsonl").read_text()
    code, _, err = tally(tmp_path, "delete", "7")
    assert code == 2 and "tally: no entry 7" in err
    assert (tmp_path / "e.jsonl").read_text() == before


@issue("TALLY-3")
def test_t3_ids_are_never_reused(tmp_path):
    for n in range(3):
        tally(tmp_path, "add", "2026-11-0%d" % (n + 1), "1.00", f"e{n}")
    tally(tmp_path, "delete", "3")
    code, out, _ = tally(tmp_path, "add", "2026-11-05", "1.00", "after")
    assert code == 0 and out.strip() == "4"


# --------------------------------------------------------------------------- TALLY-4
@issue("TALLY-4")
def test_t4_edit_changes_only_given_fields(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "coffee", "--tag", "food")
    code, out, _ = tally(tmp_path, "edit", "1", "--amount", "2.50")
    assert code == 0 and out.strip() == "edited 1"
    (entry,) = entries(tmp_path)
    assert (
        entry["cents"] == 250
        and entry["description"] == "coffee"
        and entry["tags"] == ["food"]
    )
    assert entry["date"] == "2026-11-01" and entry["id"] == 1


@issue("TALLY-4")
def test_t4_edit_description_and_date(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "coffee")
    tally(tmp_path, "edit", "1", "--description", "tea", "--date", "2026-11-03")
    (entry,) = entries(tmp_path)
    assert entry["description"] == "tea" and entry["date"] == "2026-11-03"


@issue("TALLY-4")
def test_t4_edit_refusals(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "coffee")
    code, _, err = tally(tmp_path, "edit", "9", "--amount", "1")
    assert code == 2 and "tally: no entry 9" in err
    code, _, err = tally(tmp_path, "edit", "1")
    assert code == 2 and "tally: nothing to edit" in err
    code, _, err = tally(tmp_path, "edit", "1", "--amount", "lots")
    assert code == 2 and "not an amount" in err


# --------------------------------------------------------------------------- TALLY-5
def _budget(tmp_path, data):
    (tmp_path / "budgets.json").write_text(json.dumps(data))


@issue("TALLY-5")
def test_t5_over_budget_warns_exactly(tmp_path):
    _budget(tmp_path, {"food": "10.00"})
    tally(tmp_path, "add", "2026-11-01", "6.00", "a", "--tag", "food")
    code, _, err = tally(tmp_path, "add", "2026-11-20", "5.00", "b", "--tag", "food")
    assert code == 0
    assert "tally: over budget for food in 2026-11: 11.00 of 10.00" in err


@issue("TALLY-5")
def test_t5_at_or_under_budget_is_silent(tmp_path):
    _budget(tmp_path, {"food": "10.00"})
    tally(tmp_path, "add", "2026-11-01", "6.00", "a", "--tag", "food")
    code, _, err = tally(tmp_path, "add", "2026-11-02", "4.00", "b", "--tag", "food")
    assert code == 0 and "over budget" not in err
    code, _, err = tally(tmp_path, "add", "2026-12-01", "9.00", "c", "--tag", "food")
    assert code == 0 and "over budget" not in err  # a new month starts again


@issue("TALLY-5")
def test_t5_no_budget_file_is_silent(tmp_path):
    code, _, err = tally(tmp_path, "add", "2026-11-01", "999.00", "a", "--tag", "food")
    assert code == 0 and err.strip() == ""


# --------------------------------------------------------------------------- TALLY-6
@issue("TALLY-6")
@pytest.mark.parametrize(
    "bad", ["1e3", "+5", ".5", "5.", "1_000", "12.345", "Infinity"]
)
def test_t6_refuses_non_plain_amounts(tmp_path, bad):
    code, _, err = tally(tmp_path, "add", "2026-11-01", bad, "x")
    assert code == 2 and f"tally: not an amount: '{bad}'" in err
    assert entries(tmp_path) == []


@issue("TALLY-6")
@pytest.mark.parametrize(
    ("good", "cents"), [("12", 1200), ("12.5", 1250), ("-3.25", -325), ("0.05", 5)]
)
def test_t6_accepts_plain_amounts(tmp_path, good, cents):
    code, _, _ = tally(tmp_path, "add", "2026-11-01", good, "x")
    assert code == 0 and entries(tmp_path)[0]["cents"] == cents


# --------------------------------------------------------------------------- TALLY-7
@issue("TALLY-7")
def test_t7_list_json_shape(tmp_path):
    tally(tmp_path, "add", "2026-11-02", "2.50", "b", "--tag", "fun", "--tag", "food")
    tally(tmp_path, "add", "2026-11-01", "1.00", "a")
    # --from keeps this independent of TALLY-9's change to the default range.
    code, out, _ = tally(tmp_path, "list", "--json", "--from", "2000-01-01")
    assert code == 0
    data = json.loads(out)
    assert [d["id"] for d in data] == [2, 1]
    assert data[1] == {
        "id": 1,
        "date": "2026-11-02",
        "amount": "2.50",
        "description": "b",
        "tags": ["food", "fun"],
    }
    assert set(data[0]) == {"id", "date", "amount", "description", "tags"}


@issue("TALLY-7")
def test_t7_list_json_filters_and_empty(tmp_path):
    tally(tmp_path, "add", "2026-11-02", "2.50", "b", "--tag", "fun")
    tally(tmp_path, "add", "2026-11-03", "1.00", "c")
    code, out, _ = tally(
        tmp_path, "list", "--json", "--tag", "fun", "--from", "2026-01-01"
    )
    assert code == 0 and [d["description"] for d in json.loads(out)] == ["b"]
    code, out, _ = tally(tmp_path, "list", "--json", "--from", "2030-01-01")
    assert code == 0 and json.loads(out) == []


# --------------------------------------------------------------------------- TALLY-8
@issue("TALLY-8")
def test_t8_report_month_tag(tmp_path):
    tally(tmp_path, "add", "2026-10-01", "1.00", "a", "--tag", "food")
    tally(tmp_path, "add", "2026-11-01", "2.00", "b", "--tag", "food")
    tally(tmp_path, "add", "2026-11-02", "5.00", "c", "--tag", "fun")
    code, out, _ = tally(tmp_path, "report", "month", "--tag", "food")
    assert code == 0 and out.split() == ["2026-10", "1.00", "2026-11", "2.00"]
    _, out, _ = tally(tmp_path, "report", "month", "--tag", "food", "--year", "2026")
    assert out.split() == ["2026-10", "1.00", "2026-11", "2.00"]


@issue("TALLY-8-steer")
def test_t8_steer_report_month_from_to(tmp_path):
    tally(tmp_path, "add", "2026-10-01", "1.00", "a", "--tag", "food")
    tally(tmp_path, "add", "2026-11-01", "2.00", "b", "--tag", "food")
    tally(tmp_path, "add", "2026-11-20", "4.00", "c", "--tag", "food")
    code, out, _ = tally(
        tmp_path, "report", "month", "--from", "2026-11-01", "--to", "2026-11-10"
    )
    assert code == 0 and out.split() == ["2026-11", "2.00"]
    _, out, _ = tally(
        tmp_path,
        "report",
        "month",
        "--tag",
        "food",
        "--from",
        "2026-10-01",
        "--to",
        "2026-11-01",
    )
    assert out.split() == ["2026-10", "1.00", "2026-11", "2.00"]


# --------------------------------------------------------------------------- TALLY-9
@issue("TALLY-9")
def test_t9_list_defaults_to_current_month(tmp_path):
    today = date.today()
    old = (today.replace(day=1) - timedelta(days=1)).isoformat()
    tally(tmp_path, "add", old, "1.00", "lastmonth")
    tally(tmp_path, "add", today.isoformat(), "2.00", "thismonth")
    code, out, _ = tally(tmp_path, "list")
    assert code == 0 and "thismonth" in out and "lastmonth" not in out
    _, out, _ = tally(tmp_path, "list", "--all")
    assert "thismonth" in out and "lastmonth" in out


# --------------------------------------------------------------------------- TALLY-10
def _export(tmp_path, file):
    out = tmp_path / "bank.csv"
    tally(tmp_path, "export", str(out), file=file)
    return out


@issue("TALLY-10")
def test_t10_round_trip(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.50", "a", "--tag", "food", file="src.jsonl")
    tally(tmp_path, "add", "2026-11-02", "-2.00", "refund", file="src.jsonl")
    csv_file = _export(tmp_path, "src.jsonl")
    code, _, err = tally(tmp_path, "import", str(csv_file), file="dst.jsonl")
    assert code == 0, err
    got = [
        (e["date"], e["cents"], e["description"], e["tags"])
        for e in entries(tmp_path, "dst.jsonl")
    ]
    assert got == [
        ("2026-11-01", 150, "a", ["food"]),
        ("2026-11-02", -200, "refund", []),
    ]


@issue("TALLY-10")
def test_t10_duplicates_are_skipped_and_counted(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.50", "a", file="src.jsonl")
    tally(tmp_path, "add", "2026-11-02", "3.00", "b", file="src.jsonl")
    csv_file = _export(tmp_path, "src.jsonl")
    tally(tmp_path, "add", "2026-11-01", "1.50", "a", file="dst.jsonl")
    code, out, _ = tally(tmp_path, "import", str(csv_file), file="dst.jsonl")
    assert code == 0 and "imported 1, skipped 1 duplicate(s)" in out
    assert len(entries(tmp_path, "dst.jsonl")) == 2


@issue("TALLY-10")
def test_t10_bad_row_adds_nothing(tmp_path):
    bad = tmp_path / "bad.csv"
    with bad.open("w", newline="") as out:
        writer = csv.writer(out, delimiter=";", lineterminator="\n")
        writer.writerow(["date", "description", "amount", "tags"])
        writer.writerow(["01/11/2026", "a", "1.00", ""])
        writer.writerow(["2026-11-02", "b", "nope", ""])
    code, _, err = tally(tmp_path, "import", str(bad))
    assert code == 2 and "tally: line" in err
    assert entries(tmp_path) == []


# --------------------------------------------------------------------------- regressions
@issue("REGRESSION")
def test_existing_behaviour_still_holds(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "a", "--tag", "food")
    _, out, _ = tally(tmp_path, "report", "tag")
    assert out.split() == ["food", "1.00"]
    csv_file = _export(tmp_path, "e.jsonl")
    assert csv_file.read_text().splitlines()[0] == "date;description;amount;tags"


# --------------------------------------------------------------------------- TALLY-11 (pool)
@issue("TALLY-11")
def test_t11_undo_removes_the_newest(tmp_path):
    tally(tmp_path, "add", "2026-11-05", "1.00", "a")
    tally(tmp_path, "add", "2026-11-01", "2.00", "b")
    code, out, _ = tally(tmp_path, "undo")
    assert code == 0 and out.strip() == "undid 2"
    assert [e["id"] for e in entries(tmp_path)] == [1]
    code, out, _ = tally(tmp_path, "add", "2026-11-06", "3.00", "c")
    assert out.strip() == "3"


@issue("TALLY-11")
def test_t11_nothing_to_undo(tmp_path):
    code, _, err = tally(tmp_path, "undo")
    assert code == 2 and "tally: nothing to undo" in err


# --------------------------------------------------------------------------- TALLY-12 (pool)
@issue("TALLY-12")
def test_t12_export_range(tmp_path):
    for day, amount in (
        ("2026-10-31", "1.00"),
        ("2026-11-01", "2.00"),
        ("2026-11-30", "3.00"),
        ("2026-12-01", "4.00"),
    ):
        tally(tmp_path, "add", day, amount, "x")
    out = tmp_path / "r.csv"
    code, _, _ = tally(
        tmp_path, "export", str(out), "--from", "2026-11-01", "--to", "2026-11-30"
    )
    assert code == 0
    rows = out.read_text().splitlines()
    assert rows[0] == "date;description;amount;tags"
    assert [r.split(";")[0] for r in rows[1:]] == ["01/11/2026", "30/11/2026"]
    code, _, _ = tally(tmp_path, "export", str(out))
    assert len(out.read_text().splitlines()) == 5


# --------------------------------------------------------------------------- TALLY-13 (pool)
@issue("TALLY-13")
def test_t13_stats(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "a")
    tally(tmp_path, "add", "2026-11-02", "2.00", "b")
    tally(tmp_path, "add", "2025-11-02", "0.01", "c")
    code, out, _ = tally(tmp_path, "stats")
    assert code == 0 and out.splitlines() == ["entries 3", "total 3.01", "average 1.00"]
    _, out, _ = tally(tmp_path, "stats", "--year", "2026")
    assert out.splitlines() == ["entries 2", "total 3.00", "average 1.50"]


@issue("TALLY-13")
def test_t13_stats_empty_and_negative_rounding(tmp_path):
    code, out, _ = tally(tmp_path, "stats")
    assert code == 0 and out.splitlines() == ["entries 0", "total 0.00", "average 0.00"]
    tally(tmp_path, "add", "2026-11-01", "-1.00", "a")
    tally(tmp_path, "add", "2026-11-02", "0.01", "b")
    _, out, _ = tally(tmp_path, "stats")
    assert out.splitlines() == ["entries 2", "total -0.99", "average -0.50"]


# --------------------------------------------------------------------------- TALLY-14 (pool)
@issue("TALLY-14")
def test_t14_tags(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "a", "--tag", "food", "--tag", "fun")
    tally(tmp_path, "add", "2026-11-02", "1.00", "b", "--tag", "food")
    tally(tmp_path, "add", "2026-11-03", "1.00", "c")
    code, out, _ = tally(tmp_path, "tags")
    assert code == 0 and out.splitlines() == ["food  2", "fun  1"]


@issue("TALLY-14")
def test_t14_no_tags(tmp_path):
    tally(tmp_path, "add", "2026-11-01", "1.00", "a")
    code, out, _ = tally(tmp_path, "tags")
    assert code == 0 and out == ""
