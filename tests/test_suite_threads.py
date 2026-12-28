"""No test leaves Athena's own thread running for the next one.

The guard is a fixture in ``tests/conftest.py`` that acts after the test body,
so a test cannot watch it act on itself. This one watches from outside: it runs
a generated file under the real conftest in a separate pytest process.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import textwrap


TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "src"


def test_a_thread_left_running_fails_its_own_test_and_not_the_next(tmp_path):
    (tmp_path / "test_leak.py").write_text(
        textwrap.dedent(
            """
            import threading

            from athena import agent_openapi

            LET_GO = threading.Event()


            def document(monkeypatch):
                monkeypatch.setattr(
                    agent_openapi,
                    "build_agent_openapi",
                    lambda app, transport: LET_GO.wait(timeout=60),
                )
                return agent_openapi.AgentDocument(None, None)


            def running():
                return [t for t in threading.enumerate() if t.name == "agent-openapi"]


            def test_1_joins_its_thread(monkeypatch):
                LET_GO.set()
                document(monkeypatch).start().join(timeout=60)


            def test_2_leaves_its_thread_running(monkeypatch):
                LET_GO.clear()
                document(monkeypatch).start()
                assert running()
                threading.Timer(0.2, LET_GO.set).start()


            def test_3_starts_with_no_thread_of_another_test():
                assert not running()


            def test_4_may_leave_a_thread_that_is_not_athenas():
                other = threading.Thread(target=threading.Event().wait, daemon=True)
                other.start()
                assert other.is_alive()
            """
        ),
        encoding="utf-8",
    )
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    # A plain pytest run: no inherited options, xdist or coverage.
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PYTEST_", "COV_CORE_", "COVERAGE_"))
    }
    environment["PYTHONPATH"] = os.pathsep.join([str(SRC), str(TESTS)])
    ran = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "conftest",
            "-p",
            "no:cacheprovider",
            "-c",
            str(tmp_path / "pytest.ini"),
            "--rootdir",
            str(tmp_path),
            "-rA",
            str(tmp_path / "test_leak.py"),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=300,
    )
    out = ran.stdout
    assert ran.returncode == 1, out + ran.stderr
    assert "4 passed, 1 error" in out, out
    assert "ERROR test_leak.py::test_2_leaves_its_thread_running" in out
    assert "left Athena's own thread running (agent-openapi)" in out
