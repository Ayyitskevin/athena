"""Where an Athena run's calls went, from its raw records.

    python3 patterns.py RUN_ID [RUN_ID ...]

Run it from `x1/` or `x5/` (or set MEASURED_RUNS). Per run: the patterns the
first acceptance runs' transcripts showed (reads before a claim, sessions that
did nothing else, the operator's reads of finished issues), who was shown the
project's conventions, commits under the default author, and the totals those
roll into. The specification's acceptance table (docs/plans/archive/MEASURED_SPEC.md)
is built from this and analyze.py. Counts only: nothing is inferred from text
beyond fixed markers.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

RUNS = Path(os.environ.get("MEASURED_RUNS") or Path.cwd() / "runs")
CONVENTIONS_MARK = "Commit as yourself"
ACTS = {
    "claim_issue",
    "claim_next_ready",
    "complete_claim",
    "yield_claim",
    "comment_on_issue",
    "resume_claim_handoff",
}


def rows(path):
    out = []
    for line in Path(path).read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def session(path):
    meta = json.loads(Path(str(path).replace(".jsonl", ".meta.json")).read_text())
    calls, results, result_line, hook = [], {}, None, ""
    for d in rows(path):
        t = d.get("type")
        if t == "system" and d.get("subtype") == "hook_response":
            hook += d.get("stdout") or d.get("output") or ""
        if t == "assistant":
            for c in d["message"].get("content", []):
                if c.get("type") == "tool_use":
                    calls.append(
                        {"id": c["id"], "name": c["name"], "args": c.get("input") or {}}
                    )
        elif t == "user":
            content = d["message"].get("content")
            if isinstance(content, list):
                for c in content:
                    if c.get("type") == "tool_result":
                        body = c.get("content")
                        text = (
                            body
                            if isinstance(body, str)
                            else " ".join(
                                x.get("text", "") for x in body if isinstance(x, dict)
                            )
                        )
                        results[c["tool_use_id"]] = text
        elif t == "result":
            result_line = d
    for call in calls:
        call["out"] = results.get(call["id"], "")
        call["tool"] = (
            call["name"].replace("mcp__athena__", "")
            if call["name"].startswith("mcp__athena__")
            else None
        )
    return meta, calls, result_line, hook


def issue_of(call):
    args = call["args"]
    value = args.get("issue_id", args.get("ref"))
    return None if value is None else str(value)


def measure(run):
    R = RUNS / run
    m = {
        "run": run,
        "seat_calls": 0,
        "seat_athena": 0,
        "seat_turns": 0,
        "seat_cost": 0.0,
        "seat_sessions": 0,
        "pre_claim_get_issue": 0,
        "get_issue": 0,
        "list_issue_comments_seat": 0,
        "pre_claim_work_context": 0,
        "work_context": 0,
        "work_context_bytes": 0,
        "idle_sessions": 0,
        "idle_athena_calls": 0,
        "sessions_shown_conventions": 0,
        "sessions_that_committed": 0,
        "mark_read": 0,
        "list_notifications": 0,
        "my_desk": 0,
        "my_desk_bytes": 0,
        "claim_bytes": 0,
        "claims": 0,
        "seat_errors": 0,
        "op_calls": 0,
        "op_athena": 0,
        "op_turns": 0,
        "op_cost": 0.0,
        "op_get_issue": 0,
        "op_list_comments": 0,
        "op_work_context": 0,
        "op_my_desk": 0,
        "op_my_desk_bytes": 0,
        "op_toolsearch": 0,
        "op_list_approvals": 0,
        "op_sessions": 0,
    }
    for path in sorted((R / "sessions").glob("*.jsonl")):
        meta, calls, result, hook = session(path)
        seat = meta.get("role") == "seat"
        if seat:
            m["seat_sessions"] += 1
            m["seat_calls"] += len(calls)
            if result:
                m["seat_turns"] += result.get("num_turns", 0)
                m["seat_cost"] += result.get("total_cost_usd", 0.0)
            athena = [c for c in calls if c["tool"]]
            m["seat_athena"] += len(athena)
            claimed = set()
            acted = False
            shown = CONVENTIONS_MARK in hook
            for c in calls:
                tool = c["tool"]
                if CONVENTIONS_MARK in c["out"]:
                    shown = True
                if not tool:
                    continue
                if '"code"' in c["out"][:200] and '"detail"' in c["out"][:200]:
                    m["seat_errors"] += 1
                if tool in ACTS:
                    acted = True
                if tool in ("claim_issue", "claim_next_ready") and '"work"' in c["out"]:
                    m["claims"] += 1
                    m["claim_bytes"] += len(c["out"])
                if tool == "claim_issue":
                    claimed.add(issue_of(c))
                if tool == "claim_next_ready":
                    try:
                        claimed.add(str(json.loads(c["out"])["issue"]["id"]))
                    except (ValueError, KeyError, TypeError):
                        claimed.add("?next")
                if tool == "get_issue":
                    m["get_issue"] += 1
                    if not claimed:
                        m["pre_claim_get_issue"] += 1
                if tool == "list_issue_comments":
                    m["list_issue_comments_seat"] += 1
                if tool == "get_issue_work_context":
                    m["work_context"] += 1
                    m["work_context_bytes"] += len(c["out"])
                    if issue_of(c) not in claimed and "?next" not in claimed:
                        m["pre_claim_work_context"] += 1
                if tool == "mark_notification_read":
                    m["mark_read"] += 1
                if tool == "list_notifications":
                    m["list_notifications"] += 1
                if tool == "my_desk":
                    m["my_desk"] += 1
                    m["my_desk_bytes"] += len(c["out"])
            if any(
                c["name"] == "Bash" and "commit" in json.dumps(c["args"]) for c in calls
            ):
                m["sessions_that_committed"] += 1
                if shown:
                    m["sessions_shown_conventions"] += 1
            if not acted:
                m["idle_sessions"] += 1
                m["idle_athena_calls"] += len(athena)
        else:
            m["op_sessions"] += 1
            m["op_calls"] += len(calls)
            if result:
                m["op_turns"] += result.get("num_turns", 0)
                m["op_cost"] += result.get("total_cost_usd", 0.0)
            for c in calls:
                tool = c["tool"]
                if c["name"] == "ToolSearch":
                    m["op_toolsearch"] += 1
                if not tool:
                    continue
                m["op_athena"] += 1
                if tool == "get_issue":
                    m["op_get_issue"] += 1
                if tool == "list_issue_comments":
                    m["op_list_comments"] += 1
                if tool == "get_issue_work_context":
                    m["op_work_context"] += 1
                if tool == "list_approvals":
                    m["op_list_approvals"] += 1
                if tool == "my_desk":
                    m["op_my_desk"] += 1
                    m["op_my_desk_bytes"] += len(c["out"])
    # Commits on master since the base, by author.
    git = R / "tally.git"
    if git.exists():
        log = subprocess.run(
            ["git", "--git-dir", str(git), "log", "master", "--format=%an"],
            capture_output=True,
            text=True,
        ).stdout.split("\n")
        authors = [a for a in log if a]
        m["commits"] = len(authors)
        m["commits_default_author"] = sum(a == "Claude" for a in authors)
        m["authors"] = dict((a, authors.count(a)) for a in sorted(set(authors)))
    score = (
        json.loads((R / "score.json").read_text())
        if (R / "score.json").exists()
        else {}
    )
    m["score"] = score.get("summary") or {
        k: f"{v.get('passed')}/{v.get('total')}"
        for k, v in score.items()
        if isinstance(v, dict) and "passed" in v
    }
    m["seat_cost"] = round(m["seat_cost"], 2)
    m["op_cost"] = round(m["op_cost"], 2)
    return m


def main():
    runs = sys.argv[1:]
    ms = [measure(run) for run in runs]
    keys = [k for k in ms[0] if k not in ("run", "authors", "score")]
    width = max(len(k) for k in keys)
    print(" " * width, *[f"{m['run']:>7}" for m in ms])
    for k in keys:
        print(f"{k:<{width}}", *[f"{m.get(k, ''):>7}" for m in ms])
    for m in ms:
        print(m["run"], "authors", m.get("authors"))


if __name__ == "__main__":
    main()
