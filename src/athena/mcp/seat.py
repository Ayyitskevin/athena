"""Call the installed Athena MCP using the enrolled Codex conversation's identity."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

try:
    import fcntl
    import httpx
    from athena.core.fleet_seat_commands import SLUG_PATTERN
    from athena.mcp.client import AthenaClient
    from athena.mcp.results import answer_text
    from mcp.server.fastmcp.exceptions import ToolError
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    AVAILABLE = False
else:
    AVAILABLE = True

LIFETIME = 600
THREAD = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class Hold(Exception):
    """A safe explanation for the operator, with no private client data."""


class Registry(NamedTuple):
    seats: dict[str, dict[str, Any]]
    raw: bytes
    url: str
    fingerprint: str


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise Hold("Duplicate fields in local Athena configuration.")
    return value


def private(path, kind=stat.S_ISREG):
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Hold("Check ownership and private permissions on the local Athena files.")


def read_seats(directory: Path) -> Registry:
    """Only an operator-owned local file chooses where a credential can go."""
    private(directory, stat.S_ISDIR)
    config = directory / "client.json"
    if not config.exists():
        raise Hold(
            "Configure client.json before first use. See the Athena operations guide."
        )
    private(config)
    settings = config.read_bytes()
    site = json.loads(settings, object_pairs_hook=unique)
    if not isinstance(site, dict) or site.keys() != {"base_url", "shared_account_ids"}:
        raise Hold("Set base_url and shared_account_ids in the private client.json.")
    url, shared = site["base_url"], site["shared_account_ids"]
    if (
        not isinstance(url, str)
        or not re.fullmatch(
            r"https?://(?:[a-zA-Z0-9._-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?/?", url
        )
        or urlsplit(url).port == 0
        or not isinstance(shared, list)
        or any(type(item) is not int or item < 1 for item in shared)
    ):
        raise Hold("Invalid Athena origin or shared account exclusions in client.json.")

    path = directory / "threads.json"
    private(path)
    raw = path.read_bytes()
    seats = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(seats, dict):
        raise Hold("Invalid local Athena seat mapping.")
    ids: set[int] = set()
    names: set[str] = set()
    for thread, row in seats.items():
        if (
            not THREAD.fullmatch(thread)
            or not isinstance(row, dict)
            or row.keys() != {"seat", "id", "profile"}
            or type(row["id"]) is not int
            or row["id"] < 1
            or row["id"] in shared
            or not isinstance(row["seat"], str)
            or not re.fullmatch(SLUG_PATTERN, row["seat"])
            or row["profile"] not in ("seat", "conductor")
            or row["id"] in ids
            or row["seat"] in names
        ):
            raise Hold(
                "Invalid, shared or ambiguous Athena seat. Check the local mapping."
            )
        ids.add(row["id"])
        names.add(row["seat"])
    return Registry(seats, raw, url, digest(settings + b"\x00" + raw))


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def save(path: Path, data: bytes) -> None:
    """Write a private file completely before publishing it at its destination."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()


def ticket_path(directory, row):
    return directory / f"pending-{row['seat']}.json"


def current(ticket: dict, registry: Registry) -> bool:
    now = time.time()
    return (
        ticket["before"] == registry.fingerprint
        and ticket["target"] not in registry.seats
        and now - LIFETIME < ticket["issued"] <= now
    )


def pending_request(path: Path, data: bytes, slug: str) -> dict:
    try:
        ticket = json.loads(data, object_pairs_hook=unique)
    except (ValueError, RecursionError, Hold):
        ticket = None
    # Only a well-formed request may be replaced when its time or binding changes.
    if (
        not isinstance(ticket, dict)
        or ticket.keys() != {"seat", "before", "target", "issued"}
        or ticket["seat"] != slug
        or not isinstance(ticket["before"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", ticket["before"])
        or not isinstance(ticket["target"], str)
        or not THREAD.fullmatch(ticket["target"])
        or type(ticket["issued"]) is not int
        or ticket["issued"] < 0
    ):
        raise Hold(
            f"Damaged transfer request. Ask the operator to inspect {path.name}."
        )
    return ticket


def request(directory: Path, thread: str, slug: str, registry: Registry) -> int:
    seats = registry.seats
    if thread in seats:
        raise Hold("Already enrolled. Keep the existing seat.")
    row = next((r for r in seats.values() if r["seat"] == slug), None)
    if not row:
        raise Hold("Choose an existing named Athena seat.")
    path = ticket_path(directory, row)
    existing = None
    if path.exists() or path.is_symlink():
        private(path)
        existing = path.read_bytes()
    ticket = pending_request(path, existing, slug) if existing is not None else None
    if existing is not None and ticket is not None and current(ticket, registry):
        if ticket["target"] != thread:
            raise Hold(
                "Another conversation has a pending request. Wait for it to expire."
            )
        data = existing
    else:
        ticket = dict(
            seat=slug,
            target=thread,
            before=registry.fingerprint,
            issued=int(time.time()),
        )
        data = json.dumps(ticket, sort_keys=True).encode()
        save(path, data)
    code = digest(data)[:16]
    print(
        json.dumps(
            {
                **row,
                "request": code,
                "expires": ticket["issued"] + LIFETIME,
                "operator": f"athena-seat --approve-move {code}",
            }
        )
    )
    return 0


def checked_desk(
    directory: Path,
    row: dict,
    url: str,
    *,
    run_id: str | None = None,
    display: bool = False,
):
    # Use the existing credential only after enrollment or operator confirmation.
    path = directory / (row["seat"] + ".token")
    private(path)
    token = path.read_text().strip()
    if not token:
        raise Hold("No usable credential for this Athena seat.")
    try:
        with httpx.Client(
            base_url=url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
            trust_env=False,
        ) as client:
            api = AthenaClient(client=client, run_id=run_id)
            if display:
                # Apply the same summaries, response limit and continuations as the
                # installed tool. Verify the identity from that very same read.
                from athena.mcp.server import PROFILES, build_server

                server = build_server(
                    api,
                    profile=PROFILES[row["profile"]],
                    scopes=frozenset({"read", "issue:write"}),
                )
                answer = asyncio.run(server.call_tool("my_desk", {}))
                if not isinstance(answer, tuple):
                    raise Hold("Athena did not return a structured desk.")
                desk = answer[1]
            else:
                desk = api.my_desk(lean=True, group="issue")
    except (httpx.HTTPError, RuntimeError, ValueError, ToolError):
        raise Hold(
            "Could not verify the Athena desk. Check the service and seat wiring."
        ) from None
    identity = desk.get("identity") if isinstance(desk, dict) else None
    if (
        not isinstance(identity, dict)
        or type(identity.get("id")) is not int
        or identity["id"] != row["id"]
        or identity.get("seat_slug") != row["seat"]
    ):
        raise Hold("Athena returned an unexpected seat identity.")
    if (
        identity.get("is_agent") is not True
        or identity.get("paused") is not False
        or identity.get("scopes")
        not in (["issue:write", "read"], ["read", "issue:write"])
    ):
        raise Hold(
            "Seat is inactive or its scopes differ from the expected seat configuration."
        )
    return desk, token


def find_request(directory: Path, code: str, registry: Registry):
    if re.fullmatch(r"[a-f0-9]{16}", code):
        for old, row in registry.seats.items():
            path = ticket_path(directory, row)
            if not path.exists():
                continue
            private(path)
            data = path.read_bytes()
            if digest(data)[:16] == code:
                ticket = pending_request(path, data, row["seat"])
                if current(ticket, registry):
                    return old, row, ticket, path
    raise Hold("Request missing, expired or changed. Request a new transfer.")


def approve(directory: Path, code: str, registry: Registry) -> int:
    if "CODEX_THREAD_ID" in os.environ or not sys.stdin.isatty():
        raise Hold("Approve from your own operator terminal outside Codex.")
    _, row, ticket, _ = find_request(directory, code, registry)
    phrase = f"MOVE {row['seat']} {row['id']}"
    print(
        f"Request {code} replaces the current conversation for {row['seat']} "
        f"(#{row['id']}, {row['profile']}) across projects. Check the code with the recipient.",
        file=sys.stderr,
    )
    print(
        f"Type {phrase} to retire the prior binding: ",
        file=sys.stderr,
        end="",
        flush=True,
    )
    if input() != phrase:
        raise Hold("Transfer cancelled.")
    return commit_move(directory, code, registry, ticket)


def commit_move(directory, code, registry, approved):
    """Apply a specific operator-confirmed request after a fresh desk and binding check."""
    old, row, ticket, pending = find_request(directory, code, registry)
    if ticket != approved:
        raise Hold("The confirmed request changed. Request a new transfer.")
    if read_seats(directory) != registry:
        raise Hold("Enrollment changed during confirmation. Request a new transfer.")
    checked_desk(directory, row, registry.url)
    # Only the final compare and swap needs to exclude concurrent client operations.
    with locked(directory, exclusive=True) as fd:
        if (
            read_seats(directory) != registry
            or find_request(directory, code, registry)[2] != ticket
        ):
            raise Hold(
                "Enrollment changed during verification. Request a new transfer."
            )
        backup = (
            directory
            / f"threads.{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.{code}.bak"
        )
        updated = dict(registry.seats)
        updated[ticket["target"]] = updated.pop(old)
        save(backup, registry.raw)
        os.fsync(fd)
        save(
            directory / "threads.json", (json.dumps(updated, indent=2) + "\n").encode()
        )
        # The atomic rename has committed. Cleanup failure must not invite a retry.
        try:
            pending.unlink(missing_ok=True)
            os.fsync(fd)
        except OSError:
            print(
                "Binding moved. Check pending file cleanup and disk sync.",
                file=sys.stderr,
            )
    print(
        json.dumps(
            {"moved": True, **row, "backup": backup.name, "next": "athena-seat my_desk"}
        )
    )
    return 0


def main() -> int:
    if not AVAILABLE:
        print(
            "athena-seat requires a POSIX system and the athena[mcp] extra.",
            file=sys.stderr,
        )
        return 2
    # FastMCP sets up logging. Keep the private board origin out of HTTPX INFO lines.
    http_log = logging.getLogger("httpx")
    level = http_log.level
    http_log.setLevel(max(level, logging.WARNING))
    try:
        return run()
    except Hold as error:
        print(str(error), file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print("Transfer or request interrupted. Recheck enrollment.", file=sys.stderr)
    except (OSError, ValueError, RecursionError):
        print(
            "Athena seat operation failed. Check configuration and enrollment status.",
            file=sys.stderr,
        )
    finally:
        http_log.setLevel(level)
    return 2


def run() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--status",
        action="store_true",
        help="check local enrollment without contacting Athena",
    )
    mode.add_argument(
        "--request-move",
        metavar="SEAT",
        help="request a ten-minute conversation transfer",
    )
    mode.add_argument(
        "--approve-move",
        metavar="CODE",
        help="operator only, confirm an existing request",
    )
    parser.add_argument("tool", nargs="?", help="MCP tool name, or list-tools")
    parser.add_argument("arguments", nargs="?", help="JSON object for the tool")
    args = parser.parse_args()
    directory = Path.home() / ".local/share/athena-seat-clients/openai"
    moving = args.request_move is not None or args.approve_move is not None
    if (moving or args.status) and args.tool is not None:
        raise Hold("Choose either a local operation or an Athena tool.")
    if args.approve_move is not None:
        return approve(directory, args.approve_move, read_seats(directory))
    with locked(directory, exclusive=moving):
        return dispatch(directory, args)


@contextmanager
def locked(directory, *, exclusive):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(
                fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
            )
        except BlockingIOError:
            raise Hold(
                "A seat operation is in progress. Try again after it finishes."
            ) from None
        yield fd
    finally:
        os.close(fd)


def dispatch(directory, args):
    registry = read_seats(directory)
    thread = os.environ.get("CODEX_THREAD_ID", "")
    if not THREAD.fullmatch(thread):
        raise Hold(
            "Missing or invalid CODEX_THREAD_ID. Run inside the intended Codex conversation."
        )
    if args.request_move is not None:
        return request(directory, thread, args.request_move, registry)
    entry = registry.seats.get(thread)
    if args.status:
        print(json.dumps({"enrolled": bool(entry), **(entry or {})}))
        return 0 if entry else 2
    if entry is None:
        raise Hold(
            "No enrolled Athena seat for this conversation. Resume the enrolled chat or "
            "use athena-seat --request-move SEAT for an operator-approved transfer."
        )
    args.tool = args.tool if args.tool is not None else "my_desk"
    args.arguments = args.arguments if args.arguments is not None else "{}"
    values = json.loads(args.arguments)
    if not isinstance(values, dict):
        raise Hold("Tool arguments must be a JSON object.")
    # Give the server a stable default run without publishing the thread ID.
    run_id = os.environ.get("ATHENA_RUN_ID") or "seat-" + digest(thread.encode())[:24]
    display = args.tool == "my_desk" and not values
    desk, token = checked_desk(
        directory, entry, registry.url, run_id=run_id, display=display
    )
    if display:
        print(answer_text(desk))
        return 0
    env = {
        "ATHENA_BASE_URL": registry.url,
        "ATHENA_TOKEN": token,
        "ATHENA_MCP_PROFILE": entry["profile"],
        "ATHENA_RUN_ID": run_id,
    }
    params = StdioServerParameters(
        command=str(Path(sys.executable).with_name("athena-mcp")), env=env
    )
    # Confirmation stays outside the event loop so a single Ctrl-C cancels it.
    try:
        return asyncio.run(call_mcp(params, args.tool, values))
    except (OSError, ExceptionGroup):
        raise Hold(
            "Athena MCP communication failed. A write may have completed. "
            "Check the target before retrying and verify the installed athena-mcp."
        ) from None


async def call_mcp(params, tool, values):
    # The child logs URLs and transport details. Only return tool output.
    with open(os.devnull, "w") as errlog:
        async with (
            stdio_client(params, errlog=errlog) as (rx, tx),
            ClientSession(rx, tx) as client,
        ):
            await client.initialize()
            if tool == "list-tools":
                print(json.dumps([t.name for t in (await client.list_tools()).tools]))
                return 0
            result = await client.call_tool(tool, values)
            for part in result.content:
                if part.type == "text":
                    print(part.text, file=sys.stderr if result.isError else sys.stdout)
            return int(bool(result.isError))


if __name__ == "__main__":
    sys.exit(main())
