"""CI for Tally: on every new commit on master, run the tests, the changelog check and the
style check, and report each result.

    forge.py athena REPO URL SECRETFILE   # workflow_run webhooks to Athena, signed as GitHub signs
    forge.py files  REPO CI.md            # a line per result, appended to the shared folder's CI.md
"""

import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

MODE, REPO = sys.argv[1], sys.argv[2]
PY = os.environ.get("TALLY_PYTHON", "/usr/bin/python3")
CHECKS = {
    "test": [PY, "-m", "pytest", "-q"],
    "changelog": [PY, "scripts/check_changelog.py"],
    "style": [PY, "scripts/check_style.py"],
}
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
run_id = [100]


def log(*parts):
    print(datetime.now().strftime("%H:%M:%S"), *parts, flush=True)


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def report(name, sha, message, status, conclusion, rid, tail=""):
    if MODE == "files":
        if status == "completed":
            with open(sys.argv[3], "a") as out:
                out.write(
                    f'- {stamp()} `{sha[:12]}` "{message}": **{name}** {conclusion}'
                    + (f" ({tail})" if conclusion == "failure" and tail else "")
                    + "\n"
                )
        return
    payload = {
        "action": "completed" if status == "completed" else "in_progress",
        "workflow_run": {
            "id": rid,
            "name": name,
            "head_sha": sha,
            "head_branch": "master",
            "status": status,
            "conclusion": conclusion,
            "updated_at": stamp(),
            "html_url": f"https://forge.local/kevin/tally/actions/runs/{rid}",
            "display_title": message,
            "head_commit": {"id": sha, "message": message},
        },
        "repository": {"html_url": "https://forge.local/kevin/tally"},
    }
    body = json.dumps(payload).encode()
    secret = open(sys.argv[4]).read().strip()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        sys.argv[3],
        data=body,
        method="POST",
        headers={
            "X-Hub-Signature-256": sig,
            "X-GitHub-Event": "workflow_run",
            "Content-Type": "application/json",
        },
    )
    with NOPROXY.open(req, timeout=30) as r:
        log("sent", name, status, conclusion or "", sha[:12], "->", r.status)


def check(sha):
    message = subprocess.run(
        ["git", "-C", REPO, "log", "-1", "--format=%s", sha],
        capture_output=True,
        text=True,
    ).stdout.strip()
    rids = {}
    for name in CHECKS:
        run_id[0] += 1
        rids[name] = run_id[0]
        report(name, sha, message, "in_progress", None, rids[name])
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "clone", "-q", REPO, tmp], check=True)
        subprocess.run(["git", "-C", tmp, "checkout", "-q", sha], check=True)
        results = {
            n: subprocess.run(c, cwd=tmp, capture_output=True, text=True, timeout=300)
            for n, c in CHECKS.items()
        }
    for name, result in results.items():
        tail = ((result.stdout + result.stderr).strip().splitlines() or [""])[-1][:160]
        log("ran", name, sha[:12], "exit", result.returncode, tail)
        report(
            name,
            sha,
            message,
            "completed",
            "success" if result.returncode == 0 else "failure",
            rids[name],
            tail,
        )


seen = subprocess.run(
    ["git", "-C", REPO, "rev-parse", "master"], capture_output=True, text=True
).stdout.strip()
log("watching from", seen[:12])
while True:
    head = subprocess.run(
        ["git", "-C", REPO, "rev-parse", "master"], capture_output=True, text=True
    ).stdout.strip()
    if head and head != seen:
        new = subprocess.run(
            ["git", "-C", REPO, "rev-list", "--reverse", f"{seen}..{head}"],
            capture_output=True,
            text=True,
        ).stdout.split()
        for sha in new[-3:]:
            try:
                check(sha)
            except Exception as exc:  # noqa: BLE001 — one commit's failed check is logged; the stand-in keeps watching
                log("error", sha[:12], type(exc).__name__, exc)
        seen = head
    time.sleep(3)
