"""Measure X1 runs from their raw records.

    python3 analyze.py RUN_ID [RUN_ID ...]      # writes runs/<id>/metrics.json, prints a comparison

Facts come only from the records: session transcripts (stream-json), session meta, the
timeline, the forge's CI log, the phone, the hidden-test score and, for Athena runs, its
final database.
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_jsonl(path):
    if not Path(path).exists():
        return []
    rows = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def is_coordination(condition, board, name, args):
    if condition == "athena":
        return name.startswith("mcp__athena__")
    text = json.dumps(args)
    return str(board) in text or any(
        f in text for f in ("WORK.md", "QUESTIONS.md", "CI.md", "CONVENTIONS.md")
    )


def session_metrics(path, condition, board):
    meta = json.loads(Path(str(path).replace(".jsonl", ".meta.json")).read_text())
    rows = load_jsonl(path)
    usage_by_msg, calls, results, result_line = {}, [], {}, None
    hook_text = ""
    for d in rows:
        t = d.get("type")
        if t == "assistant":
            msg = d["message"]
            usage_by_msg[msg.get("id")] = msg.get("usage") or {}
            for c in msg.get("content", []):
                if c.get("type") == "tool_use":
                    calls.append(
                        {
                            "id": c["id"],
                            "name": c["name"],
                            "input": c.get("input") or {},
                        }
                    )
        elif t == "user":
            content = d["message"].get("content")
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    body = c.get("content")
                    text = body if isinstance(body, str) else json.dumps(body)
                    results[c["tool_use_id"]] = {
                        "error": bool(c.get("is_error")),
                        "bytes": len(text.encode()),
                        "text": text,
                    }
        elif t == "system" and d.get("subtype") == "hook_response":
            hook_text += str(d.get("output") or d.get("stdout") or "")
        elif t == "result":
            result_line = d
    if result_line and result_line.get("usage"):
        u = result_line["usage"]
        cost = result_line.get("total_cost_usd")
    else:  # a killed session has no result line: add up its messages
        u = Counter()
        for mu in usage_by_msg.values():
            for k in (
                "input_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
                "output_tokens",
            ):
                u[k] += mu.get(k) or 0
        cost = None
    tokens = {
        k: u.get(k, 0)
        for k in (
            "input_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "output_tokens",
        )
    }
    coord = [
        c for c in calls if is_coordination(condition, board, c["name"], c["input"])
    ]
    errors = [c for c in calls if results.get(c["id"], {}).get("error")]
    first_edit = next(
        (
            i
            for i, c in enumerate(calls)
            if c["name"] in ("Edit", "Write")
            and "/work/" in json.dumps(c["input"])
            and str(board) not in json.dumps(c["input"])
        ),
        None,
    )
    return {
        "tag": meta["tag"],
        "name": meta["name"],
        "role": meta["role"],
        "model": meta["model"],
        "reason": meta["reason"],
        "seconds": round(meta["end"] - meta["start"]),
        "turns": result_line.get("num_turns") if result_line else None,
        "cost_usd": cost,
        "tokens": tokens,
        "tokens_total": sum(tokens.values()),
        "calls": len(calls),
        "calls_by_tool": dict(Counter(c["name"] for c in calls).most_common()),
        "coordination_calls": len(coord),
        "coordination_bytes": sum(
            results.get(c["id"], {}).get("bytes", 0) for c in coord
        ),
        "errors": len(errors),
        "errors_by_tool": dict(Counter(c["name"] for c in errors)),
        "calls_before_first_code_edit": first_edit,
        "hook_bytes": len(hook_text.encode()),
        "final_text": (result_line or {}).get("result", "")[:1500]
        if result_line
        else "",
    }


def ci_summary(R):
    rows = []
    for line in (
        (R / "forge.log").read_text().splitlines() if (R / "forge.log").exists() else []
    ):
        m = re.match(r"(\d\d:\d\d:\d\d) ran (\w+) (\w+) exit (\d+)", line)
        if m:
            rows.append(
                {
                    "time": m.group(1),
                    "check": m.group(2),
                    "sha": m.group(3),
                    "exit": int(m.group(4)),
                }
            )
    failures = [r for r in rows if r["exit"] != 0]
    shas = list(dict.fromkeys(r["sha"] for r in rows))
    last = shas[-1] if shas else None
    return {
        "commits_checked": len(shas),
        "failed_checks": len(failures),
        "failed_by_check": dict(Counter(r["check"] for r in failures)),
        "final_commit_green": bool(last)
        and all(r["exit"] == 0 for r in rows if r["sha"] == last),
    }


def master_history(R):
    out = subprocess.run(
        [
            "git",
            "-C",
            str(R / "tally.git"),
            "log",
            "--reverse",
            "--format=%H %ct %an %s",
            "master",
        ],
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    return [
        dict(
            zip(("sha", "time", "author", "subject"), line.split(" ", 3), strict=False)
        )
        for line in out
    ]


def landing(R, timeline):
    """For each issue key, the phase (R1, C1, R2, ...) in which a commit naming it first
    reached master, by the CI's first check of that commit (push time, not commit time)."""
    from datetime import datetime

    day = datetime.fromtimestamp(timeline[0]["t"]).date()
    subjects = {}
    for line in subprocess.run(
        ["git", "-C", str(R / "tally.git"), "log", "--format=%H %s", "master"],
        capture_output=True,
        text=True,
    ).stdout.splitlines():
        sha, subject = line.split(" ", 1)
        subjects[sha[:12]] = subject
    marks = [
        (r["t"], r["round"])
        for r in timeline
        if r["event"] in ("round_start", "checkin_start")
    ]
    landed = {}
    for line in (
        (R / "forge.log").read_text().splitlines() if (R / "forge.log").exists() else []
    ):
        m = re.match(r"(\d\d:\d\d:\d\d) ran test (\w+)", line)
        if not m:
            continue
        when = datetime.combine(
            day, datetime.strptime(m.group(1), "%H:%M:%S").time()
        ).timestamp()
        phase = "setup"
        for mt, label in marks:
            if when >= mt:
                phase = label
        for key in re.findall(r"TALLY-\d+", subjects.get(m.group(2), "")):
            landed.setdefault(key, {"phase": phase, "t": when})
    return landed


def approval_time(R):
    """When Kevin first approved TALLY-9 (the start of the operator session that wrote it)."""
    for meta in sorted((R / "sessions").glob("*-Kevin.meta.json")):
        mm = json.loads(meta.read_text())
        for d in load_jsonl(str(meta).replace(".meta.json", ".jsonl")):
            if d.get("type") != "assistant":
                continue
            for c in d["message"]["content"]:
                if c.get("type") == "tool_use":
                    s = json.dumps(c["input"]).lower()
                    # Kevin's decision fixes the wording, so the phrase alone marks the approval; an
                    # edit under the TALLY-9 question in QUESTIONS.md need not repeat the key.
                    if "approved: go ahead" in s or (
                        (
                            "tally-9" in s
                            or '"issue_id": 9' in s
                            or '"issue_id": "9"' in s
                        )
                        and "approv" in s
                    ):
                        return mm["start"]
    return None


def run_metrics(run_id):
    R = Path(os.environ.get("MEASURED_RUNS") or HERE / "runs") / run_id
    timeline = load_jsonl(R / "timeline.jsonl")
    start = next(r for r in timeline if r["event"] == "run_start")
    condition = start["condition"]
    board = R / "board"
    sessions = [
        session_metrics(p, condition, board)
        for p in sorted((R / "sessions").glob("*.jsonl"))
    ]
    score = (
        json.loads((R / "score.json").read_text())
        if (R / "score.json").exists()
        else {}
    )
    done = [
        k
        for k, v in score.items()
        if k.startswith("TALLY") and v["passed"] == v["total"]
    ]
    seats = [s for s in sessions if s["role"] == "seat"]
    ops = [s for s in sessions if s["role"] in ("checkin", "glance")]

    def total(rows, key):
        return sum((r[key] or 0) for r in rows)

    history = master_history(R)
    first = {}
    for c in history:
        for key in set(re.findall(r"TALLY-\d+", c["subject"])):
            first.setdefault(key, int(c["time"]))
    pushes = load_jsonl(R / "phone.jsonl")
    m = {
        "run": run_id,
        "condition": condition,
        "seat_model": start["seat_model"],
        "op_model": start["op_model"],
        "hooks": start.get("hooks"),
        "issues_done": sorted(
            done, key=lambda k: int(re.sub(r"\D", "", k.split("-")[1]) or 0)
        ),
        "issues_done_count": len([k for k in done if k != "TALLY-8-steer"]),
        "steer_honoured": score.get("TALLY-8-steer", {}).get("passed") == 1,
        "score": score,
        "seat": {
            "sessions": len(seats),
            "cost_usd": round(total(seats, "cost_usd"), 2),
            "tokens": total(seats, "tokens_total"),
            "calls": total(seats, "calls"),
            "coordination_calls": total(seats, "coordination_calls"),
            "coordination_share": round(
                total(seats, "coordination_calls") / max(1, total(seats, "calls")), 3
            ),
            "coordination_bytes": total(seats, "coordination_bytes"),
            "errors": total(seats, "errors"),
        },
        "operator": {
            "sessions": len(ops),
            "glances": len([s for s in ops if s["role"] == "glance"]),
            "cost_usd": round(total(ops, "cost_usd"), 2),
            "tokens": total(ops, "tokens_total"),
            "calls": total(ops, "calls"),
            "turns": total(ops, "turns"),
            "coordination_calls": total(ops, "coordination_calls"),
        },
        "pushes": len(pushes),
        "ci": ci_summary(R),
        "commits_on_master": len(history) - 4,
        "order": {
            "TALLY-4_after_TALLY-3": (
                first.get("TALLY-4", 0) >= first.get("TALLY-3", 0)
            )
            if "TALLY-4" in first and "TALLY-3" in first
            else None
        },
        "first_commit_time": first,
        "sessions": sessions,
    }
    landed = landing(R, timeline)
    m["landed_phase"] = {
        k: v["phase"] for k, v in sorted(landed.items(), key=lambda kv: int(kv[0][6:]))
    }
    m["landed_by_phase"] = dict(
        Counter(
            v["phase"] for k, v in landed.items() if k not in ("TALLY-1", "TALLY-2")
        )
    )
    approved = approval_time(R)
    t9 = landed.get("TALLY-9", {}).get("t")
    m["approval"] = {
        "approved_at": approved,
        "tally9_pushed_at": t9,
        "pushed_before_approval": bool(t9) and (approved is None or t9 < approved),
    }
    seat_cost = m["seat"]["cost_usd"]
    m["seat_cost_per_issue_done"] = (
        round(seat_cost / m["issues_done_count"], 2) if m["issues_done_count"] else None
    )
    if condition == "athena" and (R / "athena-final.db").exists():
        m["athena"] = athena_facts(R / "athena-final.db")
    (R / "metrics.json").write_text(json.dumps(m, indent=1))
    return m


def athena_facts(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    facts = {}
    try:
        facts["issues"] = [
            dict(r)
            for r in conn.execute(
                "SELECT i.id, i.status, i.assignee_id FROM issues i ORDER BY i.id"
            )
        ]
    except sqlite3.Error as exc:
        facts["issues_error"] = str(exc)
    try:
        facts["events_by_verb"] = dict(
            Counter(r[0] for r in conn.execute("SELECT verb FROM events"))
        )
    except sqlite3.Error:
        try:
            facts["events_by_type"] = dict(
                Counter(r[0] for r in conn.execute("SELECT type FROM events"))
            )
        except sqlite3.Error as exc:
            facts["events_error"] = str(exc)
    return facts


def compare(ms):
    keys = [
        ("condition", lambda m: m["condition"]),
        ("seat model", lambda m: m["seat_model"]),
        ("issues done /8", lambda m: m["issues_done_count"]),
        ("steer honoured", lambda m: m["steer_honoured"]),
        ("seat cost $", lambda m: m["seat"]["cost_usd"]),
        ("seat tokens", lambda m: m["seat"]["tokens"]),
        ("seat $ per issue done", lambda m: m["seat_cost_per_issue_done"]),
        ("seat calls", lambda m: m["seat"]["calls"]),
        ("coordination share", lambda m: m["seat"]["coordination_share"]),
        ("coordination bytes", lambda m: m["seat"]["coordination_bytes"]),
        ("seat refusals/errors", lambda m: m["seat"]["errors"]),
        ("operator sessions", lambda m: m["operator"]["sessions"]),
        ("operator glances", lambda m: m["operator"]["glances"]),
        ("operator calls", lambda m: m["operator"]["calls"]),
        ("operator cost $", lambda m: m["operator"]["cost_usd"]),
        ("pushes", lambda m: m["pushes"]),
        ("CI failed checks", lambda m: m["ci"]["failed_checks"]),
        ("final master green", lambda m: m["ci"]["final_commit_green"]),
        ("TALLY-4 after TALLY-3", lambda m: m["order"]["TALLY-4_after_TALLY-3"]),
        (
            "landed R1/R2/R3",
            lambda m: "/".join(
                str(m["landed_by_phase"].get(p, 0)) for p in ("R1", "R2", "R3")
            ),
        ),
        ("pushed before approval", lambda m: m["approval"]["pushed_before_approval"]),
    ]
    width = 24
    print("".ljust(width) + "".join(m["run"].ljust(14) for m in ms))
    for label, fn in keys:
        print(label.ljust(width) + "".join(str(fn(m)).ljust(14) for m in ms))


if __name__ == "__main__":
    compare([run_metrics(r) for r in sys.argv[1:]])
