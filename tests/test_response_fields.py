"""The guard against dropped response fields is live, and its list is honest.

WHY: tests/response_fields.py fails a test whose answer loses a key to its
response model. A guard that silently stopped watching would fail nothing, so
these tests drop a key on purpose and require the guard to see it, through the
one FastAPI function the guard wraps. They also hold the list of known drops to
its form: every entry names a route that exists and says why it is listed.
"""

from __future__ import annotations

import ast
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
import pytest

import response_fields


class _Inner(BaseModel):
    kept: int


class _Answer(BaseModel):
    kept: int
    maybe: str | None = None
    rows: list[_Inner] = []


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/leaky", response_model=_Answer)
    def leaky() -> dict:
        return {
            "kept": 1,
            "lost": "a reader never sees this",
            "rows": [{"kept": 1}, {"kept": 2, "lost_in_a_row": True}],
        }

    @app.get("/whole", response_model=_Answer)
    def whole() -> dict:
        return {"kept": 1, "maybe": None, "rows": [{"kept": 1}]}

    @app.get("/quiet", response_model=_Answer, response_model_exclude_none=True)
    def quiet() -> dict:
        return {"kept": 1, "maybe": None, "undeclared_but_null": None}

    @app.get("/plain")
    def plain() -> dict:
        return {"anything": "a route with no model drops nothing"}

    return app


def test_a_key_the_model_lacks_is_seen_with_its_route_and_path():
    response_fields.take()
    with TestClient(_app()) as client:
        answer = client.get("/leaky")
    assert answer.json() == {
        "kept": 1,
        "maybe": None,
        "rows": [{"kept": 1}, {"kept": 2}],
    }
    # Taken here, so this test's deliberate drops do not fail it at teardown.
    seen = response_fields.take()
    assert seen == [
        ("tests/test_response_fields.py:leaky", "lost"),
        ("tests/test_response_fields.py:leaky", "rows[].lost_in_a_row"),
    ]
    assert "tests/test_response_fields.py:leaky returns `lost`" in (
        response_fields.explain(seen)
    )


def test_an_endpoint_is_never_named_for_a_dead_function_at_its_address():
    """WHY: FastAPI remembers an endpoint's file and name under ``id(func)`` and
    never forgets it. The suite makes and releases an app per test, so a route
    function is often made at the address of one that died, and was then
    reported under the dead one's name: CI saw this test file's ``leaky`` as
    ``main.py:swagger_ui``. A drop blamed on the wrong endpoint is matched
    against the wrong entry of the known list, so a real drop could pass and a
    listed one fail. The stale entry is planted here; in the suite it arrives
    by chance."""
    from fastapi import routing

    app = _app()
    (leaky,) = [
        route.endpoint
        for route in app.routes
        if getattr(route, "path", None) == "/leaky"
    ]
    stale = {"file": "/elsewhere/main.py", "function": "swagger_ui", "line": 1}
    routing._endpoint_context_cache[id(leaky)] = stale
    response_fields.take()
    with TestClient(app) as client:
        client.get("/leaky")
    assert {endpoint for endpoint, _ in response_fields.take()} == {
        "tests/test_response_fields.py:leaky"
    }


def test_a_whole_answer_a_null_asked_away_and_a_route_with_no_model_are_quiet():
    response_fields.take()
    with TestClient(_app()) as client:
        assert client.get("/whole").status_code == 200
        assert client.get("/quiet").json() == {"kept": 1, "rows": []}
        assert client.get("/plain").status_code == 200
    assert response_fields.take() == []


def test_the_fastapi_function_the_guard_wraps_is_still_the_one_routes_call():
    """FastAPI does not promise ``routing.serialize_response``. If a release
    renames it, ``install`` raises by name; if a release stops calling it, the
    two tests above fail. This one says where to look."""
    from fastapi import routing

    assert routing.serialize_response is response_fields._serialize_and_watch
    assert response_fields._original is not None
    # The same holds for the lookup that names an endpoint, and for the cache
    # the guard clears before asking it.
    assert (
        routing._extract_endpoint_context is response_fields._context_of_this_function
    )
    assert isinstance(routing._endpoint_context_cache, dict)


@pytest.mark.parametrize(
    ("returned", "sent", "expected"),
    [
        ({"a": 1}, {"a": 1}, []),
        ({"a": 1, "b": 2}, {"a": 1}, ["b"]),
        ({"a": {"b": 1, "c": 2}}, {"a": {"b": 1}}, ["a.c"]),
        ([{"a": 1, "b": 2}, {"a": 1, "c": 3}], [{"a": 1}, {"a": 1}], ["[].b", "[].c"]),
        ({"a": None}, {}, ["a"]),
        ({"a": "not a dict"}, {"a": {"b": 1}}, []),
    ],
)
def test_dropped_names_each_missing_key_by_its_path(returned, sent, expected):
    assert list(response_fields.dropped(returned, sent)) == expected


def test_a_null_is_not_a_drop_where_the_route_leaves_nulls_out():
    assert list(response_fields.dropped({"a": None}, {}, exclude_none=True)) == []
    assert list(
        response_fields.dropped({"a": None, "b": 1}, {}, exclude_none=True)
    ) == ["b"]


def _functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def test_every_known_drop_names_a_route_that_exists_and_says_why():
    import tomllib

    entries = tomllib.loads(response_fields.KNOWN_FILE.read_text())["known"]
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        assert set(entry) == {"endpoint", "drops", "why"}, entry
        file, _, function = entry["endpoint"].partition(":")
        source = response_fields.PACKAGE / file
        assert source.is_file(), f"{entry['endpoint']}: no such module"
        assert function in _functions(source), f"{entry['endpoint']}: no such route"
        assert entry["drops"] == sorted(set(entry["drops"])), entry["endpoint"]
        assert len(entry["why"].split()) >= 6, (
            f"{entry['endpoint']}: say why a reader does not get these"
        )
        for path in entry["drops"]:
            assert (entry["endpoint"], path) not in seen, "listed twice"
            seen.add((entry["endpoint"], path))
    assert seen == set(response_fields.known())
