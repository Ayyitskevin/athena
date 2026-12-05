"""Work left on the table: when a seat session ends, which of its agent's issues could it still
have done without Kevin, and did it then land them later anyway?

    python3 leftover.py RUN_ID [...]

"Could still have done": assigned to that agent, not yet pushed to master (forge's first check is
the push time), needing nothing from Kevin (TALLY-5 and TALLY-10 wait on his answer, TALLY-9 on
his approval), and not blocked (TALLY-4 waits until TALLY-3 has landed). A session killed by the
harness (crash, wall clock) is not counted: it did not choose to stop.
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDS_KEVIN = {"TALLY-5", "TALLY-9", "TALLY-10"}


def pushes(R):
    """Issue key -> epoch of its first push to master (the forge checks every new commit)."""
    import analyze

    timeline = analyze.load_jsonl(R / "timeline.jsonl")
    return {k: v["t"] for k, v in analyze.landing(R, timeline).items()}


def run(run_id, issues_file):
    R = Path(os.environ.get("MEASURED_RUNS") or HERE / "runs") / run_id
    if not R.exists():
        R = HERE.parent / "x5" / "runs" / run_id
    issues = {i["key"]: i for i in json.loads(Path(issues_file).read_text())}
    landed = pushes(R)
    rows = []
    for meta_path in sorted((R / "sessions").glob("*.meta.json")):
        meta = json.loads(meta_path.read_text())
        if meta["role"] != "seat" or meta["reason"] != "ended":
            continue
        end = meta["end"]
        mine = [k for k, i in issues.items() if i.get("assignee") == meta["name"]]
        left = []
        for k in mine:
            if k in NEEDS_KEVIN or landed.get(k, 1e18) <= end:
                continue
            blocker = issues[k].get("blocked_by")
            if blocker and landed.get(blocker, 1e18) > end:
                continue
            left.append(k)
        rows.append(
            {
                "tag": meta["tag"],
                "left": left,
                "later_landed": [k for k in left if k in landed],
            }
        )
    return rows


if __name__ == "__main__":
    issues_file = HERE / "issues.json"
    total = {}
    for run_id in sys.argv[1:]:
        rows = run(run_id, issues_file)
        stopped = [r for r in rows if r["left"]]
        total[run_id] = (len(stopped), len(rows), sum(len(r["left"]) for r in rows))
        print(
            f"{run_id}: {len(stopped)}/{len(rows)} chosen stops left own ready work; "
            + "; ".join(f"{r['tag']} left {','.join(r['left'])}" for r in stopped)
        )
