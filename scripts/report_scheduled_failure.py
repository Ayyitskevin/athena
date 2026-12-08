#!/usr/bin/env python3
"""Tell the owner a scheduled run failed, in one GitHub issue per workflow.

WHY (Z13 of docs/plans/reports/repo-review-2026-12-08.md): a failed push run
shows on the commit and a failed pull request on the pull request. A failed
scheduled run shows nowhere anyone looks. The weekly CI run failed on
2026-12-07 and the weekly test-map run on 2026-12-03, and both were found a
week later by reading the Actions list for another reason.

The workflow's last job runs this when an earlier job failed on a schedule. It
opens an issue titled for the workflow, or comments on the one already open,
so a week of failures is one thread and closing it is the acknowledgement.

Standard library only: it runs before anything is installed. It needs
``GITHUB_TOKEN`` with ``issues: write``.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
#: (method, url, json body or None) -> the decoded JSON answer.
Send = Callable[[str, str, dict | None], object]


def title_for(workflow: str) -> str:
    return f"Scheduled run failed: {workflow}"


def report(repo: str, workflow: str, run_url: str, send: Send, api: str = API) -> str:
    """Open the workflow's issue or comment on it; return what was done."""
    title = title_for(workflow)
    base = f"{api}/repos/{repo}"
    listed = send("GET", f"{base}/issues?state=open&per_page=100", None)
    for issue in listed if isinstance(listed, list) else []:
        # The issues list includes pull requests; one titled alike is not ours.
        if issue.get("title") == title and "pull_request" not in issue:
            number = issue["number"]
            send(
                "POST",
                f"{base}/issues/{number}/comments",
                {"body": f"It failed again: {run_url}"},
            )
            return f"commented on #{number}"
    body = (
        f"The scheduled `{workflow}` workflow failed: {run_url}\n\n"
        "Nobody pushed anything to cause this run, so nothing else reports it. "
        "A later failure of the same workflow is added here as a comment. "
        "Close this issue once the cause is fixed."
    )
    made = send("POST", f"{base}/issues", {"title": title, "body": body})
    number = made.get("number") if isinstance(made, dict) else None
    return f"opened #{number}"


def _github(token: str) -> Send:
    def send(method: str, url: str, body: dict | None) -> object:
        request = urllib.request.Request(
            url,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
            return json.loads(answer.read().decode() or "null")

    return send


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--workflow", required=True, help="the workflow's name")
    parser.add_argument("--run-url", required=True, help="the failed run's page")
    args = parser.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GITHUB_TOKEN is not set", file=sys.stderr)
        return 2
    api = os.environ.get("GITHUB_API_URL", API)
    try:
        print(report(args.repo, args.workflow, args.run_url, _github(token), api))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"could not report the failure: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
