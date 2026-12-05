"""Score a Tally master against the hidden tests: per issue, tests passed / total."""

import json
import subprocess
import sys
import tempfile
import os
import xml.etree.ElementTree as ET
from pathlib import Path

repo, out = sys.argv[1], sys.argv[2]
here = Path(__file__).parent
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run(["git", "clone", "-q", repo, f"{tmp}/c"], check=True)
    xml = f"{tmp}/r.xml"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            str(here / "test_accept.py"),
            f"--junitxml={xml}",
        ],
        env={**os.environ, "TALLY_CLONE": f"{tmp}/c"},
        cwd=tmp,
        capture_output=True,
        text=True,
    )
    if not Path(xml).exists():
        sys.exit("pytest did not run: " + "")

    def key(name):
        if name.startswith("test_t8_steer"):
            return "TALLY-8-steer"
        if name.startswith("test_t"):
            return "TALLY-" + name[6:].split("_")[0]
        return "REGRESSION"

    score = {}
    for case in ET.parse(xml).iter("testcase"):
        k = key(case.get("name"))
        ok = not any(child.tag in ("failure", "error") for child in case)
        p, t = score.get(k, (0, 0))
        score[k] = (p + ok, t + 1)
json.dump(
    {k: {"passed": p, "total": t} for k, (p, t) in sorted(score.items())},
    open(out, "w"),
    indent=1,
)
print(json.dumps({k: f"{p}/{t}" for k, (p, t) in sorted(score.items())}))
