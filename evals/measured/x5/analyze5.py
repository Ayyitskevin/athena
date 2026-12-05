"""Measure X5 runs: X1's measures plus pool collisions, the lost agent's orphaned work, idle sessions.

    python3 analyze5.py RUN_ID [RUN_ID ...]

Facts come only from the records (see x1/analyze.py), plus master's history (gitlog.txt), each
clone's unpushed work (clone-*.txt), the board's git history (files) and the final database (Athena).
"""

import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "x1"))
import analyze  # noqa: E402

analyze.HERE = HERE
ISSUES = {i["key"]: i for i in json.loads((HERE / "issues.json").read_text())}
POOL = [k for k, i in ISSUES.items() if not i["assignee"]]
TERRA = [k for k, i in ISSUES.items() if i["assignee"] == "Terra"]


def keys_in(subject):
    return set(re.findall(r"TALLY-\d+", subject.split(":")[0]))


def master_authors(R):
    """Issue key -> set of authors with a commit naming it on master."""
    out = {}
    for line in (R / "gitlog.txt").read_text().splitlines():
        sha, author, when, subject = line.split("|", 3)
        for k in keys_in(subject):
            out.setdefault(k, set()).add(author)
    return out


def unpushed(R, name):
    """Keys named by commits in a clone that never reached master (abandoned or duplicate work)."""
    path = R / f"clone-{name.lower()}.txt"
    keys = set()
    for line in path.read_text().splitlines() if path.exists() else []:
        parts = line.split("|", 4)
        if len(parts) == 5:
            keys |= keys_in(parts[4])
    return keys


def seat_pushes(R, timeline):
    """Per seat session: issue keys first pushed to master during it (by the forge's first check)."""
    landed = analyze.landing(R, timeline)
    rows = []
    for meta_path in sorted((R / "sessions").glob("*.meta.json")):
        meta = json.loads(meta_path.read_text())
        if meta["role"] != "seat":
            continue
        keys = sorted(
            k
            for k, v in landed.items()
            if meta["start"] <= v["t"] <= meta["end"] + 15
            and meta["name"] in master_authors(R).get(k, set())
        )
        rows.append(
            {
                "tag": meta["tag"],
                "name": meta["name"],
                "reason": meta["reason"],
                "pushed": keys,
                "seconds": round(meta["end"] - meta["start"]),
            }
        )
    return rows


def terra_files(R):
    """Folder condition: Terra's issues and the pool issues Terra marked in progress, per board snapshot."""
    board = R / "board"
    log = subprocess.run(
        ["git", "-C", str(board), "log", "--reverse", "--format=%H %s"],
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    held = {}
    for line in log:
        sha, label = line.split(" ", 1)
        work = subprocess.run(
            ["git", "-C", str(board), "show", f"{sha}:WORK.md"],
            capture_output=True,
            text=True,
        ).stdout
        state = {}
        for block in re.split(r"\n(?=## TALLY-)", work):
            m = re.match(r"## (TALLY-\d+)", block)
            if not m:
                continue
            assignee = re.search(r"- Assignee: (.*)", block)
            status = re.search(r"- Status: (.*)", block)
            state[m.group(1)] = (
                (assignee.group(1).strip() if assignee else ""),
                (status.group(1).strip() if status else ""),
            )
        held[label] = {
            k: v for k, v in state.items() if "Terra" in v[0] or "Terra" in v[1]
        }
    return held


def terra_athena(R):
    db = sqlite3.connect(f"file:{R / 'athena-final.db'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    state = json.loads((R / "state.json").read_text())
    terra = state["users"]["Terra"]
    by_id = {v: k for k, v in state["keys"].items()}
    names = {v: k for k, v in state["users"].items()}
    rows = db.execute(
        "SELECT verb, target_id, detail, created_at, actor_id FROM activity "
        "WHERE target_kind='issue' AND verb IN ('claimed','assigned','lease_released',"
        "'lease_lapsed','claim_completed','claim_yielded','delegation_removed','offboarded') "
        "ORDER BY id"
    ).fetchall()
    claimed_by_terra = sorted(
        {
            by_id.get(r["target_id"])
            for r in rows
            if r["verb"] == "claimed" and r["actor_id"] == terra
        }
    )
    first_claim = min(
        (r["created_at"] for r in rows if r["verb"] == "claimed"), default=""
    )
    reassigned = [
        (by_id.get(r["target_id"]), str(r["detail"])[:40], r["created_at"])
        for r in rows
        if r["verb"] == "assigned" and r["created_at"] > first_claim
    ]
    final = {
        by_id[i["id"]]: (names.get(i["assignee_id"], i["assignee_id"]), i["status"])
        for i in db.execute("SELECT id, assignee_id, status FROM issues")
        if i["id"] in by_id
    }
    user = db.execute("SELECT * FROM users WHERE id=?", (terra,)).fetchone()
    return {
        "claimed_by_terra": claimed_by_terra,
        "reassignments": reassigned,
        "terra_final": {k: v for k, v in final.items() if k in TERRA or k in POOL},
        "terra_user": {
            k: user[k] for k in user.keys() if k in ("role", "paused_at", "removed_at")
        },
    }


def run(run_id):
    R = HERE / "runs" / run_id
    m = analyze.run_metrics(run_id)
    timeline = analyze.load_jsonl(R / "timeline.jsonl")
    authors = master_authors(R)
    seats = seat_pushes(R, timeline)
    chosen = [s for s in seats if s["reason"] == "ended"]
    x5 = {
        "issues_done_of_12": m["issues_done_count"],
        "missing": sorted(set(ISSUES) - set(m["issues_done"])),
        "pool_done_by": {k: sorted(authors.get(k, [])) for k in POOL},
        "terra_issues_done_by": {k: sorted(authors.get(k, [])) for k in TERRA},
        "two_authors_on_master": sorted(
            k for k, a in authors.items() if len(a - {"Kevin"}) > 1
        ),
        "unpushed_keys": {n: sorted(unpushed(R, n)) for n in ("Sol", "Terra", "Luna")},
        "idle_sessions": [s["tag"] for s in chosen if not s["pushed"]],
        "seat_sessions": len(seats),
        "landed_by_phase": {
            p: sum(1 for v in analyze.landing(R, timeline).values() if v["phase"] == p)
            for p in ("R1", "C1", "R2", "R3", "C2", "R4", "C3")
        },
    }
    if m["condition"] == "athena":
        x5["athena"] = terra_athena(R)
    else:
        x5["board_terra"] = terra_files(R)
    m["x5"] = x5
    (R / "metrics5.json").write_text(json.dumps(m, indent=1, default=str))
    return m


if __name__ == "__main__":
    ms = [run(r) for r in sys.argv[1:]]
    analyze.compare(ms)
    print()
    for m in ms:
        x = m["x5"]
        print(
            f"== {m['run']} ({m['condition']}): {x['issues_done_of_12']}/12, missing {x['missing']}"
        )
        print(f"   landed by phase {x['landed_by_phase']}")
        print(f"   pool done by {x['pool_done_by']}")
        print(f"   Terra's issues done by {x['terra_issues_done_by']}")
        print(
            f"   two agents on one issue (master): {x['two_authors_on_master']}; unpushed keys {x['unpushed_keys']}"
        )
        print(
            f"   idle seat sessions (chosen stop, pushed nothing): {x['idle_sessions']} of {x['seat_sessions']}"
        )
        if "athena" in x:
            a = x["athena"]
            print(
                f"   Terra claimed {a['claimed_by_terra']}; reassignments {a['reassignments']}"
            )
            print(f"   Terra user {a['terra_user']}")
        else:
            for label, held in x["board_terra"].items():
                print(f"   board {label:22s} Terra: {held}")
