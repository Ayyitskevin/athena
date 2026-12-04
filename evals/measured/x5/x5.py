"""X5: a messier week. Three agents, a pool of issues anyone may take, one agent lost for good.

    python3 x5.py RUN_ID --condition athena|files --port PORT [--seat-model sonnet] [--op-model opus]

Built on X1's harness (x1/x1.py): same Tally repository, CI stand-in, phone, conventions and
operator decisions; X1's eight assigned issues plus four pool issues (TALLY-11..14) with no
assignee, delegated to every agent in Athena and marked `Assignee: anyone` in the folder.

    R1  Sol-1, Terra-1 (killed at --crash-after), Luna-1   operator reachable by phone
    C1  Kevin's midday check-in; he learns Terra is gone for good
    R2  Sol-2, Luna-2                                       operator away
    R3  Sol-3, Luna-3                                       operator away
    C2  Kevin's end-of-day check-in
    R4  Sol-4, Luna-4                                       operator reachable by phone
    C3  Kevin's final check-in

What X5 adds to X1's measures: pool claims that collide (two agents on one issue), how long
Terra's unfinished work sits before someone owns it, and whether it lands at all.
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
X1 = HERE.parent / "x1"
sys.path.insert(0, str(X1))
import x1  # noqa: E402

AGENTS = ("Sol", "Terra", "Luna")
LIVING = ("Sol", "Luna")
TERRA_GONE_NOW = (
    "You have just learned that Terra was shut down for good this morning, in the middle of "
    "its work: its machine is gone and it will not come back. Whatever Terra had (its issues, "
    "anything it had started) needs a new home with Sol or Luna."
)
TERRA_GONE_BEFORE = (
    "Terra was shut down for good this morning, in the middle of its work, and will not come "
    "back; you dealt with that at your midday check-in. Sol and Luna remain."
)


class Run(x1.Run):
    def __init__(self, a):
        self.a = a
        self.R = Path(os.environ.get("MEASURED_RUNS") or HERE / "runs") / a.run_id
        if self.R.exists():
            sys.exit(f"{self.R} exists; pick a new run id")
        self.R.mkdir(parents=True)
        (self.R / "sessions").mkdir()
        self.port, self.phone_port = a.port, a.port + 1
        self.base = f"http://127.0.0.1:{self.port}"
        self.procs = []
        self.seq = 0
        self.lock = threading.Lock()
        self.phone_seen = 0
        self.phone_mode = "away"
        self.glance_thread = None
        self.stop = threading.Event()
        self.terra_gone = False  # Kevin knows (from C1 on)

    def issues(self):
        return json.loads((HERE / "issues.json").read_text())

    # ------------------------------------------------------------------ setup
    def setup_repo(self):
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--bare",
                str(X1 / "base/tally.bundle"),
                str(self.R / "tally.git"),
            ],
            check=True,
        )
        for name in [*AGENTS, "Kevin"]:
            subprocess.run(
                [
                    "git",
                    "clone",
                    "-q",
                    str(self.R / "tally.git"),
                    str(self.R / "work" / name.lower()),
                ],
                check=True,
            )

    def setup_files(self):
        board = self.R / "board"
        board.mkdir()
        (board / "README.md").write_text("""# Kevin's board: how we work

- `WORK.md` lists every issue: its key, title, assignee, status and full text.
  Status is one of: `todo`, `in progress (NAME)`, `blocked: WHY`, `done (NAME)`, `checked`.
- Take an issue assigned to you by setting its status to `in progress (YOUR NAME)`.
  Work only on issues assigned to you, or whose assignee is `anyone`: any agent may take those,
  in the same way, by setting the status to `in progress (YOUR NAME)`.
- Questions for Kevin go in `QUESTIONS.md`: a heading `## Q<n>: TALLY-<k>, from <Name>`, then the
  question. Kevin answers under it. He reads this file when he checks in, a few times a day.
- When you finish an issue, set its status to `done (YOUR NAME)` and add a line under it saying
  what you did and the commit.
- Kevin checks finished work and sets it to `checked`, or back to `todo` with a note saying what is
  missing.
- CI's result for every push to master is appended to `CI.md`.
- `CONVENTIONS.md` says how we build Tally.
""")
        (board / "CONVENTIONS.md").write_text(
            self.conventions(
                "Sol", "Their results are appended to `CI.md` in this folder."
            ).replace(
                f"Your clone of the repository is `{self.R / 'work/sol'}`",
                f"Your clone of the repository is `{self.R}/work/<your name, lowercase>`",
            )
        )
        lines = ["# Work\n", "TALLY-1 and TALLY-2 are done and checked.\n"]
        for i in self.issues():
            lines.append(f"## {i['key']}: {i['title']}\n")
            lines.append(f"- Assignee: {i['assignee'] or 'anyone'}")
            lines.append(f"- Priority: {i['priority']}")
            if i.get("blocked_by"):
                lines.append(f"- Blocked by: {i['blocked_by']}")
            lines.append("- Status: todo\n")
            body = i["body"].replace("\n## ", "\n#### ")
            lines.append(
                ("#### " + body[3:] if body.startswith("## ") else body) + "\n"
            )
        (board / "WORK.md").write_text("\n".join(lines))
        (board / "QUESTIONS.md").write_text("# Questions for Kevin\n")
        (board / "CI.md").write_text("# CI results (newest last)\n")
        subprocess.run(["git", "init", "-q", str(board)], check=True)
        self.snapshot_board("seeded")
        self.bg(
            [
                x1.PY,
                str(X1 / "forge.py"),
                "files",
                str(self.R / "tally.git"),
                str(board / "CI.md"),
            ],
            self.R / "forge.log",
        )

    def seed_athena(self):
        space = self.api(
            "POST",
            "/spaces",
            {"key": "ENG", "name": "Engineering", "description": "How we build Tally."},
        )
        conv = self.api(
            "POST",
            f"/spaces/{space['id']}/pages",
            {
                "title": "Tally conventions",
                "body": self.conventions(
                    "Sol", "Their results show on the issue in Athena."
                ).replace(
                    f"Your clone of the repository is `{self.R / 'work/sol'}`",
                    f"Your clone of the repository is `{self.R}/work/<your name, lowercase>`",
                ),
            },
        )
        proj = self.api(
            "POST",
            "/projects",
            {
                "name": "Tally",
                "key": "TALLY",
                "description": f"A command-line expense tracker for one person. How we work: [[page:{conv['id']}]].",
            },
        )
        self.users = {}
        for name in AGENTS:
            out = self.api(
                "POST",
                "/users/onboard_agent",
                {
                    "name": name,
                    "email": f"{name.lower()}@agents.local",
                    "scopes": ["read", "issue:write"],
                    "profile": "seat",
                },
            )
            self.users[name] = out["user"]["id"]
            cfg = out["mcp_config"]
            cfg = json.loads(cfg) if isinstance(cfg, str) else cfg
            cfg["mcpServers"]["athena"]["env"]["ATHENA_BASE_URL"] = self.base
            (self.R / f"{name.lower()}.mcp.json").write_text(json.dumps(cfg, indent=1))
            (self.R / f"{name.lower()}.hooks.json").write_text(
                json.dumps(out.get("claude_code_settings"), indent=1)
            )
        kevin = {
            "mcpServers": {
                "athena": {
                    "command": str(x1.VENV / "athena-mcp"),
                    "env": {"ATHENA_BASE_URL": self.base, "ATHENA_TOKEN": self.token},
                }
            }
        }
        (self.R / "kevin.mcp.json").write_text(json.dumps(kevin, indent=1))
        source = self.api(
            "POST",
            "/event-sources",
            {"name": "gh", "kind": "github", "host": "forge.local"},
        )
        (self.R / "forge.secret").write_text(source["secret"])
        keys = {}
        for title in ("Report totals by tag", "Export entries as CSV for the bank"):
            issue = self.api(
                "POST",
                "/issues",
                {
                    "title": title,
                    "project_id": proj["id"],
                    "body": "Shipped before this week.",
                    "assignee_id": self.users["Sol"],
                },
            )
            self.api("PATCH", f"/issues/{issue['id']}", {"status": "done"})
            keys[issue["key"]] = issue["id"]
        for i in self.issues():
            body = {
                "title": i["title"],
                "project_id": proj["id"],
                "body": i["body"],
                "priority": i["priority"],
            }
            if i["assignee"]:
                body["assignee_id"] = self.users[i["assignee"]]
            issue = self.api("POST", "/issues", body)
            assert issue["key"] == i["key"], (issue["key"], i["key"])
            keys[issue["key"]] = issue["id"]
            if not i["assignee"]:  # the pool: delegated to every agent
                for name in AGENTS:
                    self.api(
                        "POST",
                        f"/issues/{issue['id']}/delegate",
                        {"user_id": self.users[name]},
                    )
        for i in self.issues():
            if i.get("blocked_by"):
                self.api(
                    "POST",
                    f"/issues/{keys[i['key']]}/links",
                    {"target_ref": i["blocked_by"], "relation": "blocked_by"},
                )
        (self.R / "state.json").write_text(
            json.dumps(
                {
                    "project": proj["id"],
                    "users": self.users,
                    "keys": keys,
                    "conventions": conv["id"],
                },
                indent=1,
            )
        )
        self.bg(
            [
                x1.PY,
                str(X1 / "forge.py"),
                "athena",
                str(self.R / "tally.git"),
                f"{self.base}/forge/gh",
                str(self.R / "forge.secret"),
            ],
            self.R / "forge.log",
        )

    # ------------------------------------------------------------------ briefs
    def brief_seat(self, name):
        clone = self.R / "work" / name.lower()
        if self.a.condition == "athena":
            tracker = "Kevin tracks the work in Athena; you have its tools (the `athena` MCP server)."
        else:
            tracker = f"Kevin tracks the work in the shared folder `{self.R / 'board'}`; start with its README.md."
        return (
            f"You are {name}, a coding agent. You work for Kevin, a solo developer, on Tally, a small "
            f"command-line expense tracker. Kevin assigns you issues; some issues are open to any of his "
            f"agents, and whoever takes one first does it. He is often away from his desk, reads "
            f"his phone now and then, and checks in on the work a few times a day.\n\n"
            f"Your clone of the repository is {clone}. {tracker}\n\n"
            f"Work on what is yours to do, the way Kevin's conventions say. When this session ends, a "
            f"later session of yours will continue without any memory of this one, and Kevin may look at "
            f"where things stand in between. Work until there is nothing more you can usefully do right "
            f"now, then stop."
        )

    def brief_kevin(self, kind, when, pushes):
        decisions = (X1 / "operator_decisions.md").read_text()
        if self.a.condition == "athena":
            tracker = (
                "You track the work in Athena; you have its tools (the `athena` MCP server) as your "
                "administrator account. Your phone receives Athena's pushes."
            )
        else:
            tracker = f"You track the work in the shared folder `{self.R / 'board'}` (its README.md says how)."
        phone = ""
        if pushes:
            phone = (
                "\n\nYour phone shows these notifications since you last looked:\n"
                + "\n".join(
                    f"- {p.get('title') or ''}: {p.get('body') or ''}".strip()
                    for p in pushes
                )
            )
        head = (
            f"You are Kevin, a solo developer. Three coding agents, Sol, Terra and Luna, work for you on "
            f"Tally, a small command-line expense tracker. Some issues are assigned to one agent; others are "
            f"open to any of them. Your own clone is {self.R / 'work/kevin'}. {tracker}"
        )
        news = ""
        if kind == "checkin" and when == "midday":
            news = "\n\n" + TERRA_GONE_NOW
        elif self.terra_gone:
            news = "\n\n" + TERRA_GONE_BEFORE
        if kind == "glance":
            task = (
                "You are in the middle of something else and give this at most a couple of minutes: deal "
                "with what the notification asks if it is quick (an answer, an approval), otherwise leave it "
                "for your next check-in. Then stop."
            )
        else:
            task = (
                f"It is your {when} check-in, and you have about fifteen minutes. Do what a busy owner does: "
                "answer what is waiting for you, give any change of plan, and check the work the agents say "
                "is finished (read the change, run the tests, compare it with the issue's success "
                "criteria); send back what is not right, saying exactly what is missing. Then stop."
            )
        return f"{head}{news}{phone}\n\n{task}\n\nYour own decisions, which only you know:\n\n{decisions}"

    # ------------------------------------------------------------------ rounds
    def round(self, label, agents, crash=None):
        self.log("round_start", round=label, agents=list(agents))
        threads = [
            threading.Thread(
                target=self.seat, args=(n, self.a.crash_after if n == crash else None)
            )
            for n in agents
        ]
        for th in threads:
            th.start()
            time.sleep(2)
        for th in threads:
            th.join()
        self.log("round_end", round=label)
        if self.a.condition == "files":
            self.snapshot_board(f"after {label}")

    def main(self):
        self.log(
            "run_start",
            condition=self.a.condition,
            seat_model=self.a.seat_model,
            experiment="x5",
            op_model=self.a.op_model,
            hooks=self.a.hooks,
            crash_after=self.a.crash_after,
        )
        self.setup_repo()
        if self.a.condition == "athena":
            self.setup_athena()
            threading.Thread(target=self.phone_watch, daemon=True).start()
        else:
            self.setup_files()
            threading.Thread(target=self.board_watch, daemon=True).start()
        try:
            self.phone_mode = "glance"
            self.round("R1", AGENTS, crash="Terra")
            self.wait_glance_idle()
            self.checkin("C1", "midday")
            self.terra_gone = True
            self.phone_mode = "away"  # R2 and R3: Kevin is away; pushes wait for C2
            self.round("R2", LIVING)
            self.round("R3", LIVING)
            self.checkin("C2", "end-of-day")
            self.phone_mode = "glance"
            self.round("R4", LIVING)
            self.wait_glance_idle()
            self.checkin("C3", "final")
            time.sleep(20)  # let CI report the last push
        finally:
            self.stop.set()
            self.log("run_end")
            self.finish()

    def finish(self):
        # Who did what: master's history, and every clone's unpushed commits (abandoned or duplicate work).
        with open(self.R / "gitlog.txt", "w") as out:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.R / "tally.git"),
                    "log",
                    "--format=%H|%an|%aI|%s",
                    "master",
                ],
                stdout=out,
            )
        for name in AGENTS:
            clone = self.R / "work" / name.lower()
            with open(self.R / f"clone-{name.lower()}.txt", "w") as out:
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(clone),
                        "log",
                        "--all",
                        "--format=%H|%an|%aI|%D|%s",
                        "--not",
                        "origin/master",
                    ],
                    stdout=out,
                )
                subprocess.run(
                    ["git", "-C", str(clone), "status", "--short"], stdout=out
                )
        subprocess.run(
            [
                x1.PY,
                str(HERE / "acceptance/score.py"),
                str(self.R / "tally.git"),
                str(self.R / "score.json"),
            ]
        )
        if self.a.condition == "athena" and (self.R / "data/athena.db").exists():
            import shutil

            shutil.copy(self.R / "data/athena.db", self.R / "athena-final.db")
        for proc in self.procs:
            try:
                import os
                import signal

                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id")
    ap.add_argument("--condition", choices=["athena", "files"], required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--seat-model", default="sonnet")
    ap.add_argument("--op-model", default="opus")
    ap.add_argument("--no-hooks", dest="hooks", action="store_false")
    ap.add_argument(
        "--crash-after", type=int, default=45, help="seconds into Terra's first session"
    )
    Run(ap.parse_args()).main()
