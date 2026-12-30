"""Run the actual CLI on fake private files. No real desk, token, or registration."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from athena.mcp import seat

CLI = Path(seat.__file__)
OLD = "11111111-1111-4111-8111-111111111111"
NEW = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"
LEAD = {"seat": "alpha-lead", "id": 21, "profile": "conductor"}
PEER = {"seat": "peer", "id": 22, "profile": "seat"}


class SeatTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / ".local/share/athena-seat-clients/openai"
        self.root.mkdir(parents=True, mode=0o700)
        self.config = self.root / "client.json"
        self.configure()
        self.mapping = self.root / "threads.json"
        self.seats = {OLD: LEAD, OTHER: PEER}
        self.save(self.seats)
        self.original = self.mapping.read_bytes()
        self.api = self.enterContext(patch.object(seat, "AthenaClient"))
        self.identity = {
            "id": 21,
            "seat_slug": "alpha-lead",
            "is_agent": True,
            "paused": False,
            "scopes": ["read", "issue:write"],
        }
        self.api.return_value.my_desk.return_value = {
            "identity": self.identity,
            "work": {},
        }
        self.stdio = self.enterContext(
            patch(
                "athena.mcp.seat.stdio_client",
                side_effect=AssertionError("unexpected MCP call"),
            )
        )

    def configure(self, url="https://board.example", shared=None):
        self.config.write_text(
            json.dumps(
                {
                    "base_url": url,
                    "shared_account_ids": [77] if shared is None else shared,
                }
            )
        )
        self.config.chmod(0o600)

    def save(self, data):
        self.mapping.write_text(json.dumps(data))
        self.mapping.chmod(0o600)

    def wired(self):
        path = self.root / (LEAD["seat"] + ".token")
        path.write_text("fake-private-value")
        path.chmod(0o600)

    def call(self, *args, thread=NEW, expected=0, answer=None, tty=False, run=None):
        out, err = io.StringIO(), io.StringIO()
        env = {"HOME": str(self.home)}
        if run is not None:
            env["ATHENA_RUN_ID"] = run
        env["ATHENA_BASE_URL"] = "https://other.example"
        if thread is not None:
            env["CODEX_THREAD_ID"] = thread
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(sys, "argv", [str(CLI), *args]),
            patch("sys.stdin.isatty", return_value=tty),
            patch("builtins.input", return_value=answer) as prompt,
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            try:
                rc = seat.main()
            except SystemExit as exc:
                rc = exc.code
        text = out.getvalue() + err.getvalue()
        self.assertEqual(rc, expected, text)
        for private in [OLD, NEW, OTHER, "fake-private-value", "server-private-value"]:
            self.assertNotIn(private, text)
        return out.getvalue(), err.getvalue(), prompt

    def test_new_conversation_has_actionable_refusal(self):
        out, err, _ = self.call("my_desk", expected=2)
        self.assertEqual(out, "")
        self.assertIn("--request-move", err)
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.api.assert_not_called()
        self.stdio.assert_not_called()

    def test_missing_harness_is_distinct_and_cannot_request(self):
        for thread in [None, "", "invalid"]:
            out, err, _ = self.call("my_desk", thread=thread, expected=2)
            self.assertIn("CODEX_THREAD_ID", err)
            self.assertEqual(out, "")
        self.api.assert_not_called()

    def test_status_offline_for_known_and_missing_seats(self):
        out, _, _ = self.call("--status", thread=OLD)
        self.assertEqual(json.loads(out), {"enrolled": True, **LEAD})
        out, _, _ = self.call("--status", expected=2)
        self.assertEqual(json.loads(out), {"enrolled": False})
        self.api.assert_not_called()

    def request(self):
        out, _, _ = self.call("--request-move", LEAD["seat"])
        result = json.loads(out)
        self.assertRegex(result["request"], r"^[0-9a-f]{16}$")
        self.assertEqual(result["id"], LEAD["id"])
        self.assertEqual(result["seat"], LEAD["seat"])
        self.assertEqual(self.mapping.read_bytes(), self.original)
        return result["request"]

    def approve(self, code, **kw):
        options = dict(thread=None, tty=True, answer="MOVE alpha-lead 21")
        options.update(kw)
        return self.call("--approve-move", code, **options)

    def test_request_is_local_only_and_does_not_authorize_itself(self):
        code = self.request()
        self.assertEqual(code, self.request())
        self.call("my_desk", expected=2)
        for changes in (
            {"thread": NEW},
            {"thread": OTHER},
            {"tty": False},
            {"answer": "yes"},
            {"answer": "MOVE peer 22"},
        ):
            self.approve(code, expected=2, **changes)
        self.api.assert_not_called()
        self.assertEqual(self.mapping.read_bytes(), self.original)

    def test_one_operator_approved_move_preserves_all_other_assignments(self):
        code = self.request()
        self.wired()
        out, _, _ = self.approve(code)
        self.assertEqual(json.loads(out)["moved"], True)
        self.assertEqual(
            json.loads(self.mapping.read_bytes()), {NEW: LEAD, OTHER: PEER}
        )
        self.assertEqual(self.mapping.stat().st_mode & 0o777, 0o600)
        backups = list(self.root.glob("threads.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), self.original)
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
        self.api.return_value.my_desk.assert_called_once_with(lean=True, group="issue")
        self.approve(code, expected=2)
        self.call("my_desk", thread=OLD, expected=2)
        self.api.return_value.my_desk.assert_called_once()
        desk, _, _ = self.call()
        self.assertEqual(json.loads(desk)["identity"], self.identity)
        self.assertEqual(self.api.return_value.my_desk.call_count, 2)

    def test_invalid_seat_or_existing_conversation_never_requests(self):
        for slug, thread in [
            ("unknown", NEW),
            ("../test", NEW),
            ("peer", OLD),
            ("alpha-lead", OLD),
            ("alpha-lead", None),
        ]:
            self.call("--request-move", slug, thread=thread, expected=2)
        self.assertCountEqual(self.root.iterdir(), [self.mapping, self.config])
        self.api.assert_not_called()

    def test_denies_mismatch_or_unavailable_before_changing_registry(self):
        code = self.request()
        self.wired()
        for override in (
            {"id": 77},
            {"id": True},
            {"seat_slug": "peer"},
            {"paused": True},
            {"is_agent": False},
            {"scopes": ["read"]},
            {"scopes": ["read", "issue:write", "docs:write"]},
        ):
            self.api.return_value.my_desk.return_value = {
                "identity": self.identity | override
            }
            self.approve(code, expected=2)
            self.assertEqual(self.original, self.mapping.read_bytes())
        self.api.return_value.my_desk.side_effect = RuntimeError("server-private-value")
        self.approve(code, expected=2)
        self.assertEqual(self.original, self.mapping.read_bytes())
        self.assertFalse(list(self.root.glob("*.bak")))

    def test_mapping_drift_or_expiry_requires_a_new_request(self):
        with patch("time.time", return_value=1000):
            code = self.request()
        for moment in (999, 1600):
            with patch("time.time", return_value=moment):
                self.approve(code, expected=2)
        self.save({OLD: LEAD | {"profile": "seat"}, OTHER: PEER})
        with patch("time.time", return_value=1100):
            self.approve(code, expected=2)
        self.api.assert_not_called()
        self.assertEqual(json.loads(self.mapping.read_bytes())[OLD]["profile"], "seat")

    def test_competing_requests_keep_the_first_until_expiry(self):
        with patch("time.time", return_value=1000):
            first = self.request()
        alternate = "44444444-4444-4444-8444-444444444444"
        with patch("time.time", return_value=1300):
            self.call("--request-move", "alpha-lead", thread=alternate, expected=2)
            self.assertEqual(first, self.request())
        with patch("time.time", return_value=1601):
            new, _, _ = self.call("--request-move", "alpha-lead", thread=alternate)
            self.assertNotEqual(json.loads(new)["request"], first)
            self.approve(first, expected=2)
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.api.assert_not_called()

    def test_no_exclusive_lock_during_operator_or_network_wait(self):
        import fcntl

        code = self.request()
        self.wired()

        def other_seat(**kw):
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            finally:
                os.close(fd)
            return {"identity": self.identity}

        self.api.return_value.my_desk.side_effect = other_seat
        self.approve(code)

    def test_failure_between_backup_and_replace_keeps_original_and_pending(self):
        code = self.request()
        self.wired()
        real = os.replace

        def interrupt(src, dest):
            if dest == self.mapping:
                raise OSError("server-private-value")
            real(src, dest)

        with patch("os.replace", side_effect=interrupt):
            self.approve(code, expected=2)
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.assertEqual(self.request(), code)
        self.assertEqual(
            next(self.root.glob("threads.*.bak")).read_bytes(), self.original
        )
        self.approve(code)

    def test_failure_after_replace_reports_that_the_move_landed(self):
        code = self.request()
        self.wired()
        pending = next(self.root.glob("pending-*.json"))
        unlink = Path.unlink

        def cleanup(path, *args, **kw):
            if path == pending:
                raise OSError("server-private-value")
            return unlink(path, *args, **kw)

        with patch.object(Path, "unlink", cleanup):
            out, err, _ = self.approve(code)
        self.assertTrue(json.loads(out)["moved"])
        self.assertIn("cleanup", err)
        self.approve(code, expected=2)
        self.assertEqual(
            json.loads(self.mapping.read_bytes()), {NEW: LEAD, OTHER: PEER}
        )

    def test_desk_change_before_commit_keeps_newer_mapping(self):
        code = self.request()
        self.wired()
        new_rows = {OLD: LEAD, NEW: PEER}

        def changed(**kw):
            self.save(new_rows)
            return {"identity": self.identity}

        self.api.return_value.my_desk.side_effect = changed
        self.approve(code, expected=2)
        self.assertEqual(json.loads(self.mapping.read_bytes()), new_rows)
        self.assertFalse(list(self.root.glob("*.bak")))

    def test_guard_shared_ids_duplicates_malformed_rows_and_files(self):
        for change in (
            {"seat": "peer"},
            {"id": 77},
            {"id": 22},
            {"id": True},
            {"seat": "../invalid"},
            {"seat": "invalid_underscore"},
            {"profile": "full"},
        ):
            self.save({OLD: LEAD | change, OTHER: PEER})
            self.call("my_desk", thread=OLD, expected=2)
        self.mapping.write_text('{"key":1,"key":2}')
        self.call("--status", expected=2)
        self.save(self.seats)
        self.mapping.chmod(0o644)
        self.call("--status", expected=2)
        self.mapping.chmod(0o600)
        other = self.root / "copy"
        self.mapping.rename(other)
        self.mapping.symlink_to(other)
        self.call("--status", expected=2)
        self.api.assert_not_called()

    def test_identity_mismatch_never_forwards_mcp_operation(self):
        self.wired()
        self.api.return_value.my_desk.return_value = {
            "identity": self.identity | {"id": 22}
        }
        for name in ("list-tools", "claim_issue", "my_desk"):
            self.call(name, "{}", thread=OLD, expected=2)
        self.assertEqual(self.api.return_value.my_desk.call_count, 3)
        self.stdio.assert_not_called()

    def test_mcp_paths_preserve_expected_seat_profile_and_run(self):
        from unittest.mock import AsyncMock, MagicMock

        self.wired()
        fake = MagicMock()
        fake.initialize = AsyncMock()
        fake.list_tools = AsyncMock()
        fake.list_tools.return_value.tools = [type("Result", (), {"name": "one"})()]
        fake.call_tool = AsyncMock()
        fake.call_tool.return_value.isError = False
        fake.call_tool.return_value.content = [
            type("Item", (), {"type": "text", "text": "response"})()
        ]
        session = MagicMock()
        session.return_value.__aenter__.return_value = fake
        self.stdio.side_effect = None
        self.stdio.return_value.__aenter__.return_value = ("rx", "tx")
        with patch.object(seat, "ClientSession", session):
            out, _, _ = self.call("list-tools", thread=OLD)
            self.assertEqual(json.loads(out), ["one"])
            out, _, _ = self.call("get_issue", '{"issue_id":21}', thread=OLD)
            self.assertEqual(out, "response\n")
            fake.call_tool.assert_awaited_once_with("get_issue", {"issue_id": 21})
            params = self.stdio.call_args.args[0]
            self.assertEqual(params.env["ATHENA_MCP_PROFILE"], "conductor")
            self.assertEqual(params.env["ATHENA_BASE_URL"], "https://board.example")
            self.assertEqual(
                params.command, str(Path(sys.executable).with_name("athena-mcp"))
            )
            self.assertNotIn(OLD, params.env["ATHENA_RUN_ID"])
            self.assertTrue(params.env["ATHENA_RUN_ID"])
            self.call("list-tools", thread=OLD, run="example-run")
            self.assertEqual(
                self.stdio.call_args.args[0].env["ATHENA_RUN_ID"], "example-run"
            )
            self.assertEqual(
                str(self.api.call_args.kwargs["client"].base_url),
                "https://board.example",
            )
            fake.call_tool.return_value.isError = True
            out, err, _ = self.call("get_issue", "{}", thread=OLD, expected=1)
            self.assertEqual(out, "")
            self.assertEqual(err, "response\n")

    def test_changed_request_after_confirmation_is_refused(self):
        code = self.request()
        self.wired()
        pending = next(self.root.glob("pending-*.json"))

        def change(**kw):
            ticket = json.loads(pending.read_bytes())
            ticket["target"] = "55555555-5555-4555-8555-555555555555"
            pending.write_text(json.dumps(ticket))
            return {"identity": self.identity}

        self.api.return_value.my_desk.side_effect = change
        self.approve(code, expected=2)
        self.assertEqual(self.mapping.read_bytes(), self.original)

    def test_registry_lock_conflict_does_not_publish_anything(self):
        import fcntl

        code = self.request()
        self.wired()
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            self.approve(code, expected=2)
        finally:
            os.close(fd)
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.assertEqual(code, self.request())

    def test_move_does_not_depend_on_working_directory_or_pane_name(self):
        code = self.request()
        self.wired()
        self.approve(code)
        with contextlib.chdir(self.home):
            out, _, _ = self.call("--status")
            self.assertEqual(json.loads(out), {"enrolled": True, **LEAD})
        with contextlib.chdir(self.root):
            out, _, _ = self.call("--status", thread=OTHER)
            self.assertEqual(json.loads(out), {"enrolled": True, **PEER})

    def test_one_interrupt_cancels_terminal_confirmation_before_reading_credentials(
        self,
    ):
        import pty
        import select
        import signal
        import subprocess
        import time

        code = self.request()
        # Only the synthetic HOME is available. The approval prompt must terminate
        # on the first interrupt, before reading or using any seat credential.
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        proc = subprocess.Popen(
            [sys.executable, "-IB", str(CLI), "--approve-move", code],
            env={"HOME": str(self.home), "PATH": os.defpath},
            stdin=slave,
            stdout=slave,
            stderr=slave,
        )
        output = b""
        try:
            deadline = time.monotonic() + 8
            while b"to retire the prior binding:" not in output:
                ready, _, _ = select.select(
                    [master], [], [], max(0, deadline - time.monotonic())
                )
                self.assertTrue(ready, output)
                output += os.read(master, 4096)
            proc.send_signal(signal.SIGINT)
            try:
                self.assertEqual(proc.wait(timeout=1.5), 2)
            except subprocess.TimeoutExpired:
                self.fail("the first interrupt left the operator prompt active")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.assertEqual(self.request(), code)

    def test_config_cannot_silently_choose_a_different_site_or_allow_shared_ids(self):
        self.wired()
        self.config.unlink()
        self.call(thread=OLD, expected=2)
        for url in (
            "https://",
            "file:///tmp",
            "https://user:secret@board.example",
            "http://board.example/path",
            "http://board.example?x",
            "https://board.example#",
            "http://board.example:70000",
            "http://board.example:invalid",
            "https://board.exa mple",
            "http://board.example\n",
            "http://board.example:0",
            "https://board.example\\bad",
            123,
        ):
            self.configure(url)
            self.call(thread=OLD, expected=2)
        for ids in ([True], [0], ["77"], {}, [LEAD["id"]]):
            self.configure(shared=ids)
            self.call(thread=OLD, expected=2)
        self.configure()
        self.config.chmod(0o644)
        self.call(thread=OLD, expected=2)
        self.api.assert_not_called()

    def test_config_is_bound_to_the_request_and_rechecked_before_commit(self):
        code = self.request()
        self.wired()
        self.configure("https://another.example")
        self.approve(code, expected=2)
        self.api.assert_not_called()
        new_code = self.request()
        self.assertNotEqual(code, new_code)

        def change(**kw):
            self.configure(shared=[77, 99])
            return {"identity": self.identity}

        self.api.return_value.my_desk.side_effect = change
        self.approve(new_code, expected=2)
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.assertFalse(list(self.root.glob("*.bak")))

    def test_inactive_or_unexpected_scope_cannot_dispatch_an_ordinary_tool(self):
        self.wired()
        for change in (
            {"paused": True},
            {"is_agent": False},
            {"scopes": ["read", "admin"]},
        ):
            self.api.return_value.my_desk.return_value = {
                "identity": self.identity | change
            }
            self.call(thread=OLD, expected=2)
        self.stdio.assert_not_called()

    def test_rejects_invalid_commands_and_missing_private_files_before_dispatch(self):
        self.call("--status", "list-tools", thread=OLD, expected=2)
        self.call("get_issue", "[]", thread=OLD, expected=2)
        self.call("get_issue", "{", thread=OLD, expected=2)
        self.call(thread=OLD, expected=2)
        self.wired()
        (self.root / "alpha-lead.token").write_text("")
        self.call(thread=OLD, expected=2)
        self.config.write_text("{}")
        self.call(thread=OLD, expected=2)
        self.configure()
        self.mapping.write_text("[]")
        self.call(thread=OLD, expected=2)
        self.api.assert_not_called()
        self.stdio.assert_not_called()

    def test_timing_out_during_the_desk_check_does_not_move_the_binding(self):
        self.wired()
        with patch("time.time", return_value=1000) as clock:
            code = self.request()

            def delayed(**kw):
                clock.return_value = 1600
                return {"identity": self.identity}

            self.api.return_value.my_desk.side_effect = delayed
            self.approve(code, expected=2)
            self.api.return_value.my_desk.assert_called_once()
        self.assertEqual(self.mapping.read_bytes(), self.original)
        self.assertFalse(list(self.root.glob("*.bak")))

    def test_transport_failure_does_not_print_private_values(self):
        self.wired()
        self.stdio.side_effect = OSError("server-private-value")
        out, err, _ = self.call("list-tools", thread=OLD, expected=2)
        self.assertEqual(out, "")
        self.assertIn("athena-mcp", err)

    def test_slug_uses_the_same_rules_as_the_seat_directory(self):
        self.save({OLD: LEAD | {"seat": "2nd-builder"}})
        out, _, _ = self.call("--status", thread=OLD)
        self.assertEqual(json.loads(out)["seat"], "2nd-builder")
        self.api.assert_not_called()

    def test_missing_mcp_extra_has_an_actionable_error(self):
        with patch.object(seat, "AVAILABLE", False):
            _, err, _ = self.call(thread=OLD, expected=2)
        self.assertIn("athena[mcp]", err)
        self.api.assert_not_called()

    def test_default_desk_keeps_mcp_budget_and_a_way_to_read_omitted_rows(self):
        from athena.mcp.server import DEFAULT_RESPONSE_BUDGET

        self.wired()
        rows = [
            {
                "issue": {"id": n, "title": "t" * 240, "body": "body" * 500},
                "runbook": {"suggested_spaces": [{"name": "x" * 100}] * 7},
            }
            for n in range(20)
        ]
        self.api.return_value.my_desk.return_value = {
            "identity": self.identity,
            "work": {
                "delegations": {
                    "items": rows,
                    "limit": 20,
                    "has_more": False,
                    "next_offset": None,
                }
            },
        }
        out, _, _ = self.call(thread=OLD)
        self.assertLessEqual(len(out.strip()), DEFAULT_RESPONSE_BUDGET)
        shown = json.loads(out)
        self.assertEqual(shown["identity"], self.identity)
        lane = shown["work"]["delegations"]
        self.assertTrue(lane["has_more"])
        self.assertGreater(len(lane["items"]), 0)
        self.assertTrue(all("body" not in item["issue"] for item in lane["items"]))
        self.assertEqual(
            shown["_truncated"]["work.delegations.items"]["next"],
            {
                "tool": "list_my_delegated_work",
                "arguments": {"offset": len(lane["items"])},
            },
        )
        self.api.return_value.my_desk.assert_called_once_with(lean=True, group="issue")

    def test_desk_reports_the_operator_message_for_this_run_in_one_read(self):
        import httpx
        from athena.mcp.client import AthenaClient

        self.wired()
        requests = []

        def desk(request):
            requests.append(request)
            headers = {}
            if request.headers.get("X-Athena-Run") == "seat-example":
                headers["X-Athena-Asked"] = "run_control=13; kind=pause; total=1"
            return httpx.Response(
                200, json={"identity": self.identity}, headers=headers
            )

        real_client = httpx.Client
        with (
            self.assertNoLogs("httpx", level="INFO"),
            patch.object(seat, "AthenaClient", AthenaClient),
            patch.object(
                httpx,
                "Client",
                side_effect=lambda **kw: real_client(
                    transport=httpx.MockTransport(desk), **kw
                ),
            ),
        ):
            out, err, _ = self.call("my_desk", thread=OLD, run="seat-example")
        self.assertEqual(err, "")
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.path, "/desk")
        self.assertEqual(requests[0].headers.get("X-Athena-Run"), "seat-example")
        self.assertEqual(
            json.loads(out)["_asked"]["run_control"], {"id": 13, "kind": "pause"}
        )

    def test_interrupted_write_warns_to_check_the_result_before_retrying(self):
        self.wired()
        self.stdio.side_effect = ExceptionGroup(
            "lost reply", [OSError("server-private-value")]
        )
        _, err, _ = self.call("create_issue", "{}", thread=OLD, expected=2)
        self.assertIn("may have completed", err)
        self.assertIn("before retrying", err)
        self.stdio.assert_called_once()

    def test_damaged_pending_request_is_named_and_preserved(self):
        self.request()
        pending = next(self.root.glob("pending-*.json"))
        pending.write_text("{")
        _, err, _ = self.call("--request-move", LEAD["seat"], expected=2)
        self.assertIn(pending.name, err)
        self.assertEqual(pending.read_bytes(), b"{")
        self.api.assert_not_called()

    def test_damaged_object_cannot_be_replaced_as_an_expired_request(self):
        self.request()
        pending = next(self.root.glob("pending-*.json"))
        good = json.loads(pending.read_bytes())
        for malformed in (
            {},
            good | {"seat": "wrong"},
            good | {"before": "not-a-digest"},
            good | {"target": True},
            good | {"issued": False},
            good | {"extra": 1},
        ):
            with self.subTest(fields=list(malformed)):
                raw = json.dumps(malformed).encode()
                pending.write_bytes(raw)
                _, err, _ = self.call("--request-move", LEAD["seat"], expected=2)
                self.assertIn(pending.name, err)
                self.assertEqual(pending.read_bytes(), raw)
        self.api.assert_not_called()
