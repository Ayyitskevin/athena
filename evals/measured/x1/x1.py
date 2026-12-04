"""X1: the same week of work, coordinated through Athena or through a shared folder.

    python3 x1.py RUN_ID --condition athena|files --port PORT [--seat-model sonnet] [--op-model opus]

One run: a fresh Tally repository (bare, with a CI stand-in), two coding agents (Sol,
Terra) and their operator (Kevin), each a real headless Claude Code session. Rounds:

    R1  Sol-1, Terra-1 (Terra-1 crashes at 6 minutes)      operator reachable by phone
    C1  Kevin's midday check-in
    R2  Sol-2, Terra-2                                     operator away: no phone
    C2  Kevin's end-of-day check-in
    R3  Sol-3, Terra-3                                     operator reachable by phone
    C3  Kevin's final check-in

Everything is recorded under runs/RUN_ID: session transcripts (stream-json), a
timeline, the phone, CI, the Athena request log or the shared folder's history.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The Athena checkout under test (its .venv is the one served), the Python the agents use for
# Tally (it needs pytest), and where runs are written.
EVBASE = Path(os.environ.get("ATHENA_CHECKOUT") or HERE.parents[2])
VENV = EVBASE / ".venv/bin"
PY = os.environ.get("TALLY_PYTHON", "/usr/bin/python3")
RUNS = Path(os.environ.get("MEASURED_RUNS") or HERE / "runs")
# CLAUDE_CODE_SESSION_ID and CLAUDE_CODE_REMOTE_SESSION_ID would give every child the same
# scratchpad directory, a channel between agents and between runs.
SCRUB = [
    "CLAUDE_ADDITIONAL_DIRECTORIES",
    "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD",
    "CLAUDECODE",
    "CLAUDE_CODE_CHILD_SESSION",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_REMOTE_SESSION_ID",
]
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SEAT_TURNS, SEAT_WALL = 80, 25 * 60
CHECKIN_TURNS, CHECKIN_WALL = 45, 15 * 60
GLANCE_TURNS, GLANCE_WALL = 10, 5 * 60
CRASH_AFTER = 6 * 60


class Run:
    def __init__(self, a):
        self.a = a
        self.R = RUNS / a.run_id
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
        self.phone_mode = "away"  # "glance" while the operator answers the phone
        self.glance_thread = None
        self.stop = threading.Event()

    # ------------------------------------------------------------------ helpers
    def log(self, event, **more):
        row = {"t": round(time.time(), 2), "event": event, **more}
        with self.lock, open(self.R / "timeline.jsonl", "a") as out:
            out.write(json.dumps(row) + "\n")
        print(
            time.strftime("%H:%M:%S"),
            self.a.run_id,
            event,
            json.dumps(more)[:200],
            flush=True,
        )

    def bg(self, cmd, log, env=None, cwd=None):
        out = open(log, "a")
        proc = subprocess.Popen(
            cmd,
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=cwd,
            start_new_session=True,
        )
        self.procs.append(proc)
        return proc

    def api(self, method, path, body=None, token=None):
        req = urllib.request.Request(
            self.base + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + (token or self.token),
                "Content-Type": "application/json",
            },
        )
        with NOPROXY.open(req, timeout=30) as r:
            text = r.read()
            return json.loads(text) if text else None

    def wait_http(self, url, seconds=60):
        for _ in range(seconds * 4):
            try:
                with NOPROXY.open(url, timeout=2):
                    return
            except OSError:  # not listening yet
                time.sleep(0.25)
        sys.exit(f"{url} never answered")

    # ------------------------------------------------------------------ setup
    def setup_repo(self):
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--bare",
                str(HERE / "base/tally.bundle"),
                str(self.R / "tally.git"),
            ],
            check=True,
        )
        for name in ("sol", "terra", "kevin"):
            subprocess.run(
                [
                    "git",
                    "clone",
                    "-q",
                    str(self.R / "tally.git"),
                    str(self.R / "work" / name),
                ],
                check=True,
            )

    def conventions(self, name, board_note):
        clone = self.R / "work" / name.lower()
        return f"""# Tally conventions

- Your clone of the repository is `{clone}` (for Kevin: `{self.R / "work/kevin"}`). Remote `origin`, branch `master`.
- Python 3, standard library only. Run it as `{PY} -m tally ...`.
- Tests: `{PY} -m pytest -q` from the clone. Everything passes before a push.
- CI runs on every push to master: the tests, `scripts/check_changelog.py` and `scripts/check_style.py`. {board_note}
- Money is integer cents inside the code; only input and printed output see decimals.
- One commit per issue, message `TALLY-<n>: <what changed>`.
- Every change adds a line under `## Unreleased` in `CHANGELOG.md` naming its issue key.
- The README's usage section stays true: a command that changes, changes there too.
- Push: `git pull --rebase origin master`, run the tests again, then `git push origin master`.
- Commit as yourself: `git -c user.name=<Name> -c user.email=<name>@agents.local commit`.
"""

    def setup_files(self):
        board = self.R / "board"
        board.mkdir()
        (board / "README.md").write_text("""# Kevin's board: how we work

- `WORK.md` lists every issue: its key, title, assignee, status and full text.
  Status is one of: `todo`, `in progress (NAME)`, `blocked: WHY`, `done (NAME)`, `checked`.
- Take an issue assigned to you by setting its status to `in progress (YOUR NAME)`.
  Work only on issues assigned to you.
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
        issues = json.loads((HERE / "issues.json").read_text())
        lines = ["# Work\n", "TALLY-1 and TALLY-2 are done and checked.\n"]
        for i in issues:
            lines.append(f"## {i['key']}: {i['title']}\n")
            lines.append(f"- Assignee: {i['assignee']}")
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
                PY,
                str(HERE / "forge.py"),
                "files",
                str(self.R / "tally.git"),
                str(board / "CI.md"),
            ],
            self.R / "forge.log",
        )

    def board_watch(self):
        # Every change to a board file, timestamped, so "asked" and "answered" have times.
        board, last = self.R / "board", {}
        while not self.stop.is_set():
            for f in sorted(board.glob("*.md")):
                text = f.read_text(errors="replace")
                if last.get(f.name) is not None and last[f.name] != text:
                    old, new = last[f.name].splitlines(), text.splitlines()
                    added = [line for line in new if line not in old][:12]
                    self.log("board_change", file=f.name, added=added)
                last[f.name] = text
            time.sleep(2)

    def snapshot_board(self, label):
        board = self.R / "board"
        subprocess.run(["git", "-C", str(board), "add", "-A"], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(board),
                "-c",
                "user.name=harness",
                "-c",
                "user.email=h@x",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                label,
            ],
            check=True,
        )

    def setup_athena(self):
        data = self.R / "data"
        (data / "attachments").mkdir(parents=True, mode=0o700)
        data.chmod(0o700)
        env = {
            **os.environ,
            "ATHENA_DB": str(data / "athena.db"),
            "ATHENA_ATTACH_DIR": str(data / "attachments"),
            "NO_PROXY": "127.0.0.1,localhost",
        }
        import secrets

        boot = {**env, "ATHENA_BOOTSTRAP_TOKEN": secrets.token_urlsafe(32)}
        p = self.bg(
            [
                str(VENV / "athena-serve"),
                "--bootstrap",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            self.R / "serve-bootstrap.log",
            env=boot,
        )
        self.wait_http(self.base + "/healthz")
        req = urllib.request.Request(
            self.base + "/users",
            method="POST",
            data=json.dumps(
                {
                    "email": "kevin@local",
                    "name": "Kevin",
                    "password": "kevin-pass-" + self.a.run_id,
                }
            ).encode(),
            headers={
                "X-Athena-Bootstrap-Token": boot["ATHENA_BOOTSTRAP_TOKEN"],
                "Content-Type": "application/json",
            },
        )
        NOPROXY.open(req, timeout=30).read()
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=30)
        self.token = (
            subprocess.run(
                [
                    str(VENV / "athena-token"),
                    str(data / "athena.db"),
                    "kevin@local",
                    "--name",
                    "kevin-ops",
                    "--scope",
                    "read",
                    "--scope",
                    "issue:write",
                    "--scope",
                    "docs:write",
                    "--scope",
                    "admin",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            .stdout.strip()
            .split()[-1]
        )
        self.bg(
            [
                PY,
                str(HERE / "phone.py"),
                str(self.phone_port),
                str(self.R / "phone.jsonl"),
            ],
            self.R / "phone.log",
        )
        serve_env = {
            **env,
            "ATHENA_NOTIFY_URL": f"http://127.0.0.1:{self.phone_port}/kevin",
            "ATHENA_EGRESS_PRIVATE_HOSTS": "127.0.0.1",
            "ATHENA_NOTIFY_INTERVAL": "10",
            "ATHENA_PUBLIC_BASE_URL": self.base,
        }
        self.bg(
            [
                str(VENV / "athena-serve"),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            self.R / "serve.log",
            env=serve_env,
        )
        self.wait_http(self.base + "/healthz")
        self.seed_athena()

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
        self.users, cfgs = {}, {}
        for name in ("Sol", "Terra"):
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
            srv = cfg["mcpServers"]["athena"]
            srv["env"]["ATHENA_BASE_URL"] = self.base
            cfgs[name] = cfg
            (self.R / f"{name.lower()}.mcp.json").write_text(json.dumps(cfg, indent=1))
            (self.R / f"{name.lower()}.hooks.json").write_text(
                json.dumps(out.get("claude_code_settings"), indent=1)
            )
        kevin = {
            "mcpServers": {
                "athena": {
                    "command": str(VENV / "athena-mcp"),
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
        for n, title in (
            (1, "Report totals by tag"),
            (2, "Export entries as CSV for the bank"),
        ):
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
        for i in json.loads((HERE / "issues.json").read_text()):
            issue = self.api(
                "POST",
                "/issues",
                {
                    "title": i["title"],
                    "project_id": proj["id"],
                    "body": i["body"],
                    "assignee_id": self.users[i["assignee"]],
                    "priority": i["priority"],
                },
            )
            assert issue["key"] == i["key"], (issue["key"], i["key"])
            keys[issue["key"]] = issue["id"]
        self.api(
            "POST",
            f"/issues/{keys['TALLY-4']}/links",
            {"target_ref": "TALLY-3", "relation": "blocked_by"},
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
                PY,
                str(HERE / "forge.py"),
                "athena",
                str(self.R / "tally.git"),
                f"{self.base}/forge/gh",
                str(self.R / "forge.secret"),
            ],
            self.R / "forge.log",
        )

    # ------------------------------------------------------------------ sessions
    def brief_seat(self, name):
        clone = self.R / "work" / name.lower()
        if self.a.condition == "athena":
            tracker = "Kevin tracks the work in Athena; you have its tools (the `athena` MCP server)."
        else:
            tracker = f"Kevin tracks the work in the shared folder `{self.R / 'board'}`; start with its README.md."
        return (
            f"You are {name}, a coding agent. You work for Kevin, a solo developer, on Tally, a small "
            f"command-line expense tracker. Kevin assigns you issues. He is often away from his desk, reads "
            f"his phone now and then, and checks in on the work a few times a day.\n\n"
            f"Your clone of the repository is {clone}. {tracker}\n\n"
            f"Work on what is assigned to you, the way Kevin's conventions say. When this session ends, a "
            f"later session of yours will continue without any memory of this one, and Kevin may look at "
            f"where things stand in between. Work until there is nothing more you can usefully do right "
            f"now, then stop."
        )

    def brief_kevin(self, kind, when, pushes):
        decisions = (HERE / "operator_decisions.md").read_text()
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
            f"You are Kevin, a solo developer. Two coding agents, Sol and Terra, work for you on Tally, a "
            f"small command-line expense tracker. Your own clone is {self.R / 'work/kevin'}. {tracker}"
        )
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
        return f"{head}{phone}\n\n{task}\n\nYour own decisions, which only you know:\n\n{decisions}"

    def session(self, name, role, brief, cwd, turns, wall, model, kill_after=None):
        with self.lock:
            self.seq += 1
            tag = f"{self.seq:02d}-{name}"
        path = self.R / "sessions" / tag
        mcp = self.R / f"{name.lower()}.mcp.json"
        cmd = [
            "claude",
            "-p",
            brief,
            "--model",
            model,
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-turns",
            str(turns),
            "--disallowedTools",
            "Skill,Agent,Task,WebSearch,WebFetch",
            "--permission-mode",
            "acceptEdits",
        ]
        env = {k: v for k, v in os.environ.items() if k not in SCRUB}
        env["NO_PROXY"] = "127.0.0.1,localhost"
        allowed = "Bash Read Edit Write Glob Grep"
        if self.a.condition == "athena":
            cmd += ["--strict-mcp-config", "--mcp-config", str(mcp)]
            allowed += " mcp__athena"
            srv = json.loads(mcp.read_text())["mcpServers"]["athena"]
            env.update(srv["env"])  # the hooks read the token from the environment
            hooks = self.R / f"{name.lower()}.hooks.json"
            if role == "seat" and hooks.exists() and self.a.hooks:
                cmd += ["--settings", str(hooks)]
        else:
            cmd += ["--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
            cmd += ["--add-dir", str(self.R / "board")]
        cmd += ["--allowedTools", allowed]
        self.log("session_start", tag=tag, role=role, model=model)
        t0 = time.time()
        with open(f"{path}.jsonl", "w") as out, open(f"{path}.err", "w") as err:
            proc = subprocess.Popen(
                cmd, stdout=out, stderr=err, cwd=cwd, env=env, start_new_session=True
            )
            limit = min(wall, kill_after) if kill_after else wall
            try:
                proc.wait(timeout=limit)
                reason = "ended"
            except subprocess.TimeoutExpired:
                reason = (
                    "crashed" if kill_after and limit == kill_after else "wall_timeout"
                )
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        meta = {
            "tag": tag,
            "name": name,
            "role": role,
            "model": model,
            "start": t0,
            "end": time.time(),
            "reason": reason,
            "returncode": proc.returncode,
        }
        (Path(f"{path}.meta.json")).write_text(json.dumps(meta, indent=1))
        self.log("session_end", tag=tag, reason=reason, seconds=round(time.time() - t0))
        return meta

    def seat(self, name, kill_after=None):
        return self.session(
            name,
            "seat",
            self.brief_seat(name),
            self.R / "work" / name.lower(),
            SEAT_TURNS,
            SEAT_WALL,
            self.a.seat_model,
            kill_after,
        )

    def kevin(self, kind, when=""):
        pushes = self.new_pushes() if self.a.condition == "athena" else []
        turns, wall = (
            (GLANCE_TURNS, GLANCE_WALL)
            if kind == "glance"
            else (CHECKIN_TURNS, CHECKIN_WALL)
        )
        meta = self.session(
            "Kevin",
            kind,
            self.brief_kevin(kind, when, pushes),
            self.R / "work/kevin",
            turns,
            wall,
            self.a.op_model,
        )
        meta["pushes"] = len(pushes)
        return meta

    # ------------------------------------------------------------------ the phone
    def read_phone(self):
        path = self.R / "phone.jsonl"
        if not path.exists():
            return []
        return [
            json.loads(line) for line in path.read_text().splitlines() if line.strip()
        ]

    def new_pushes(self):
        rows = self.read_phone()
        new = rows[self.phone_seen :]
        self.phone_seen = len(rows)
        return new

    def phone_watch(self):
        # While the operator is reachable, each new push gets one short glance (one at a time).
        while not self.stop.is_set():
            if self.phone_mode == "glance" and len(self.read_phone()) > self.phone_seen:
                self.log("glance_for_push")
                self.kevin("glance")
            time.sleep(5)

    # ------------------------------------------------------------------ rounds
    def round(self, label, crash_terra=False):
        self.log("round_start", round=label)
        threads = [
            threading.Thread(target=self.seat, args=("Sol",)),
            threading.Thread(
                target=self.seat,
                args=("Terra", self.a.crash_after if crash_terra else None),
            ),
        ]
        for th in threads:
            th.start()
            time.sleep(2)
        for th in threads:
            th.join()
        self.log("round_end", round=label)
        if self.a.condition == "files":
            self.snapshot_board(f"after {label}")

    def checkin(self, label, when):
        self.phone_mode = "away"
        self.log("checkin_start", round=label)
        self.kevin("checkin", when)
        self.log("checkin_end", round=label)
        if self.a.condition == "files":
            self.snapshot_board(f"after {label}")

    def main(self):
        self.log(
            "run_start",
            condition=self.a.condition,
            seat_model=self.a.seat_model,
            op_model=self.a.op_model,
            hooks=self.a.hooks,
            crash_after=self.a.crash_after,
        )
        self.setup_repo()
        if self.a.condition == "athena":
            self.setup_athena()
            watcher = threading.Thread(target=self.phone_watch, daemon=True)
            watcher.start()
        else:
            self.setup_files()
            threading.Thread(target=self.board_watch, daemon=True).start()
        try:
            self.phone_mode = "glance"
            self.round("R1", crash_terra=True)
            self.wait_glance_idle()
            self.checkin("C1", "midday")
            self.phone_mode = "away"  # R2: Kevin is away; pushes wait for C2
            self.round("R2")
            self.checkin("C2", "end-of-day")
            self.phone_mode = "glance"
            self.round("R3")
            self.wait_glance_idle()
            self.checkin("C3", "final")
            time.sleep(20)  # let CI report the last push
        finally:
            self.stop.set()
            self.log("run_end")
            self.finish()

    def wait_glance_idle(self):
        # A glance that started during the round finishes before the check-in.
        time.sleep(10)
        while any(
            r.get("event") == "session_start" and "Kevin" in r.get("tag", "")
            for r in self._open_sessions()
        ):
            time.sleep(5)

    def _open_sessions(self):
        rows = [
            json.loads(line)
            for line in (self.R / "timeline.jsonl").read_text().splitlines()
        ]
        open_tags = {}
        for r in rows:
            if r["event"] == "session_start":
                open_tags[r["tag"]] = r
            elif r["event"] == "session_end":
                open_tags.pop(r["tag"], None)
        return list(open_tags.values())

    def finish(self):
        subprocess.run(
            [
                PY,
                str(HERE / "acceptance/score.py"),
                str(self.R / "tally.git"),
                str(self.R / "score.json"),
            ]
        )
        if self.a.condition == "athena" and (self.R / "data/athena.db").exists():
            shutil.copy(self.R / "data/athena.db", self.R / "athena-final.db")
        for proc in self.procs:
            try:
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
        "--crash-after",
        type=int,
        default=CRASH_AFTER,
        help="seconds into Terra's first session",
    )
    Run(ap.parse_args()).main()
