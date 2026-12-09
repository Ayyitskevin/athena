"""Every key an endpoint returns reaches its reader, or the suite says so.

WHY: a FastAPI ``response_model`` silently removes every key the model does not
declare. Athena builds its answers as dicts in one module and declares their
models in another, so a field added to the dict and not to the model vanished
over REST (and over MCP, which reads REST) with every test green. It hid the
opening P5 added to a work context, and a review of the whole suite
(docs/plans/reports/repo-review-2026-12-08.md, B1) found 95 such fields on 43
endpoints: two security counters, the tag a delegated issue is claimed with,
and a password hash that only the model kept out of the answer.

This module watches every answer the suite produces. ``install`` wraps the one
FastAPI function that applies a response model; ``dropped`` compares the keys
an endpoint returned with the keys that came out. tests/conftest.py fails a
test that drops a key ``response_fields.toml`` does not list. That file is the
debt that existed when the guard arrived: an entry may be removed, and adding
one needs a reason a reviewer accepts.

FastAPI does not promise ``routing.serialize_response``. It is read here and
nowhere else, and tests/test_response_fields.py fails by name if it moves.

A drop is reported under its endpoint's file and function, which FastAPI
works out once and remembers under ``id(function)`` for good. A suite that
makes and releases an app per test makes route functions at the addresses of
dead ones, and FastAPI then names the new one for the dead one.
``install`` also replaces that lookup with one that remembers by the function
itself and forgets it when it dies.

Audit which listed entries the suite still meets (one that no test meets any
more should be deleted):

    RESPONSE_FIELDS_LOG=/tmp/drops python -m pytest -n 4 -q
    python tests/response_fields.py /tmp/drops
"""

from __future__ import annotations

from collections.abc import Iterator
import json
import os
from pathlib import Path
import sys
import threading
import tomllib
from typing import Any
import weakref

from fastapi import routing

import athena

REPO = Path(__file__).resolve().parent.parent
# Where the package under test really is, wherever this file has been copied
# (tests/test_suite_memory.py runs the conftest from a directory of its own).
PACKAGE = Path(athena.__file__).resolve().parent
KNOWN_FILE = Path(__file__).with_name("response_fields.toml")
# Not an ATHENA_ name: athena-serve warns about every ATHENA_ variable it does
# not know, and tests that start it would see the warning.
LOG_ENV = "RESPONSE_FIELDS_LOG"

#: (endpoint, path) of each drop seen since the last ``take``.
_seen: list[tuple[str, str]] = []
_lock = threading.Lock()
_logged: set[tuple[str, str]] = set()
_original = None
_original_context = None
#: An endpoint function to its context, for as long as the function lives.
_contexts: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def endpoint_name(context: Any) -> str:
    """``core/users_api.py:create`` for a route of Athena's, else its file
    relative to the repository (a test's own little app)."""
    context = context or {}
    file = Path(str(context.get("file") or "unknown"))
    for base in (PACKAGE, REPO):
        try:
            file = file.resolve().relative_to(base)
            break
        except ValueError:
            continue
    return f"{file.as_posix()}:{context.get('function') or 'unknown'}"


def dropped(returned: Any, sent: Any, *, exclude_none: bool = False) -> Iterator[str]:
    """Paths of the keys in ``returned`` that are missing from ``sent``.

    A list's elements share one path (``items[].issue_etag``). A null under
    ``response_model_exclude_none`` is skipped: the route asked for that.
    """
    yield from sorted(set(_dropped(returned, sent, "", exclude_none)))


def _dropped(returned: Any, sent: Any, at: str, exclude_none: bool) -> Iterator[str]:
    if isinstance(returned, dict) and isinstance(sent, dict):
        for key, value in returned.items():
            path = f"{at}.{key}" if at else str(key)
            if key not in sent:
                if not (value is None and exclude_none):
                    yield path
            else:
                yield from _dropped(value, sent[key], path, exclude_none)
    elif isinstance(returned, (list, tuple)) and isinstance(sent, list):
        for mine, theirs in zip(returned, sent, strict=False):
            yield from _dropped(mine, theirs, f"{at}[]", exclude_none)


async def _serialize_and_watch(*, field=None, response_content, **options):
    sent = await _original(field=field, response_content=response_content, **options)
    # Only a route with a model can drop anything, only a dict or a list has
    # keys, and a route that names its own include or exclude chose its drops.
    if (
        field is None
        or not isinstance(response_content, (dict, list, tuple))
        or options.get("include")
        or options.get("exclude")
    ):
        return sent
    shown = json.loads(sent) if isinstance(sent, (bytes, str)) else sent
    paths = list(
        dropped(response_content, shown, exclude_none=bool(options.get("exclude_none")))
    )
    if paths:
        endpoint = endpoint_name(options.get("endpoint_ctx"))
        with _lock:
            _seen.extend((endpoint, path) for path in paths)
            _log(endpoint, paths)
    return sent


def _log(endpoint: str, paths: list[str]) -> None:
    directory = os.environ.get(LOG_ENV)
    if not directory:
        return
    fresh = [(endpoint, path) for path in paths if (endpoint, path) not in _logged]
    if not fresh:
        return
    _logged.update(fresh)
    Path(directory).mkdir(parents=True, exist_ok=True)
    with open(Path(directory) / f"drops-{os.getpid()}.jsonl", "a") as out:
        for found in fresh:
            out.write(json.dumps(found) + "\n")


def _context_of_this_function(func: Any) -> Any:
    """The endpoint's context, never one a dead function left at its address."""
    try:
        return _contexts[func]
    except (KeyError, TypeError):
        pass
    # FastAPI's own memory is keyed by address: drop what it holds for this one
    # before asking, so the answer is worked out from this function.
    getattr(routing, "_endpoint_context_cache", {}).pop(id(func), None)
    context = _original_context(func)
    try:
        _contexts[func] = context
    except TypeError:
        pass  # Not something a weak reference can hold; ask afresh each time.
    return context


def install() -> None:
    """Wrap FastAPI's serializer, and its endpoint lookup, once per process."""
    global _original, _original_context
    if _original is not None:
        return
    original = getattr(routing, "serialize_response", None)
    context = getattr(routing, "_extract_endpoint_context", None)
    if original is None or context is None:
        raise RuntimeError(
            "fastapi.routing.serialize_response or _extract_endpoint_context is "
            "gone: tests/response_fields.py watches dropped response fields "
            "through them and needs their new names"
        )
    _original, _original_context = original, context
    routing.serialize_response = _serialize_and_watch
    routing._extract_endpoint_context = _context_of_this_function


def take() -> list[tuple[str, str]]:
    """The drops seen since the last call, each once, and forget them."""
    with _lock:
        found = sorted(set(_seen))
        _seen.clear()
    return found


def known(path: Path = KNOWN_FILE) -> dict[tuple[str, str], str]:
    """(endpoint, path) to its reason, for every listed drop."""
    listed: dict[tuple[str, str], str] = {}
    for entry in tomllib.loads(path.read_text())["known"]:
        for field_path in entry["drops"]:
            listed[(entry["endpoint"], field_path)] = entry["why"]
    return listed


def explain(found: list[tuple[str, str]]) -> str:
    lines = [f"  {endpoint} returns `{path}`" for endpoint, path in found]
    return (
        "a response model drops what its endpoint returns:\n"
        + "\n".join(lines)
        + "\nDeclare the field on the route's response model if a reader should"
        " get it, or stop returning it. tests/response_fields.toml lists the"
        " drops that predate this guard; a new entry there needs a reason."
    )


def unused(directory: Path) -> list[tuple[str, str]]:
    """Listed drops no logged run met."""
    met: set[tuple[str, str]] = set()
    for log in Path(directory).glob("drops-*.jsonl"):
        for line in log.read_text().splitlines():
            endpoint, path = json.loads(line)
            met.add((endpoint, path))
    return sorted(set(known()) - met)


if __name__ == "__main__":
    stale = unused(Path(sys.argv[1]))
    for endpoint, path in stale:
        print(f"no test met: {endpoint} {path}")
    print(f"{len(stale)} of {len(known())} listed drops were not met")
    raise SystemExit(1 if stale else 0)
