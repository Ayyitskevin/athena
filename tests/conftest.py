"""Shared test configuration.

The production default for the X-Athena-Actor header is now OFF (see
`athena.config`): an unconfigured, network-exposed instance must not trust a
spoofable identity header. The existing suite, however, models the *trusted
local box* mode where that header IS the identity — almost every test
authenticates by sending `X-Athena-Actor`. So we re-enable it by default here.

Tests that specifically exercise the locked-down default flip it back off inside
the test (e.g. `monkeypatch.setattr(config, "TRUST_ACTOR_HEADER", False)`).
`athena.core.identity` reads the flag at call time, so a per-test override takes
effect immediately.
"""

from datetime import UTC, datetime
import functools
import sqlite3
import threading

import fastapi.dependencies.models as fastapi_dependency_models
import httpx
import hypothesis
from fastapi.testclient import TestClient
import pytest
import response_fields

from athena import config
from athena.core import clock as app_clock
from athena.core import db, passwords, users_api

_TEST_BOOTSTRAP_TOKEN = "test-bootstrap-token-0000000000000001"

# --- a migrated database is copied, not rebuilt (K1) --------------------------
#
# Almost every test starts an app on an empty database file, and an empty file
# means every migration again: 0.2 s of the 0.22 s an app took to start, some
# seven thousand times a run. A worker now migrates an empty database once per
# migration inventory, keeps that database in memory, and every later empty
# database takes its pages through SQLite's backup API (about 10 ms).
#
# Nothing about the result differs from migrating: the pages are the ones the
# same migrations wrote, and ``db.migrate`` still runs afterwards, so the
# checksum ledger is validated on every database as it is in production. Only a
# database with no objects at all is filled this way. One that already has a
# table (an upgrade, a restore, a half-built fixture) and one a test gave a
# different inventory (``migration_inventory_through``) go through the real
# migrations. tests/test_suite_template_database.py holds both halves.
_real_migrate = db.migrate
_migrated_templates: dict[
    tuple[tuple[str, str], ...], tuple[sqlite3.Connection, list[str]]
] = {}
_template_lock = threading.Lock()


def _is_empty_database(conn: sqlite3.Connection) -> bool:
    return (
        not conn.in_transaction
        and conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0
    )


def _migrate_from_template(conn: sqlite3.Connection) -> list[str]:
    if not _is_empty_database(conn):
        return _real_migrate(conn)
    inventory = tuple((m.version, m.checksum) for m in db._migration_inventory())
    with _template_lock:
        template = _migrated_templates.get(inventory)
        if template is None:
            applied = _real_migrate(conn)
            # Kept only once every migration applied: a failed run is never a
            # template. Thread-shared because TestClient starts each app on a
            # thread of its own; the lock above serialises its use.
            snapshot = sqlite3.connect(":memory:", check_same_thread=False)
            conn.backup(snapshot)
            _migrated_templates[inventory] = (snapshot, applied)
            return applied
        snapshot, applied = template
        snapshot.backup(conn)
    # The real call on the copy: nothing is pending, and the ledger is checked.
    assert _real_migrate(conn) == []
    return list(applied)


db.migrate = _migrate_from_template

# FastAPI memoises "is this callable async/a generator?" in module-level
# lru_caches keyed by the endpoint and dependency callables themselves. Athena's
# route handlers are closures defined inside create_app(), so every cached key
# keeps one whole app — routers, templates, settings — alive for the life of the
# process: about 8 MB per app-building test, which is enough to run a full
# `pytest -n 4` out of memory. Production builds one app per process and is
# unaffected. The caches are found by type, not by name, so a FastAPI upgrade
# that adds or renames one is still cleared; test_suite_memory.py fails if any
# app outlives its test again.
_FASTAPI_CALLABLE_CACHES = tuple(
    cache
    for cache in vars(fastapi_dependency_models).values()
    if isinstance(cache, functools._lru_cache_wrapper)
)


@pytest.fixture(autouse=True)
def release_each_tests_app():
    yield
    for cache in _FASTAPI_CALLABLE_CACHES:
        cache.cache_clear()


# --- a field an endpoint returns reaches its reader (Z8) ----------------------
#
# A response model silently removes every key it does not declare, so a field
# added to an answer and not to its model never arrived, with every test green.
# tests/response_fields.py watches each answer the suite produces; a test that
# drops a key tests/response_fields.toml does not list fails here, naming the
# endpoint and the key.
response_fields.install()
_KNOWN_RESPONSE_DROPS = response_fields.known()


@pytest.fixture(autouse=True)
def every_returned_field_reaches_its_reader():
    response_fields.take()
    yield
    new = [
        found for found in response_fields.take() if found not in _KNOWN_RESPONSE_DROPS
    ]
    if new:
        pytest.fail(response_fields.explain(new), pytrace=False)


@pytest.fixture(autouse=True)
def synthetic_testclient_network_boundary(monkeypatch):
    """Permit only TestClient's synthetic socket and exact HTTP(S) authorities."""
    monkeypatch.setattr(config, "NETWORK_MODE", "_test")
    monkeypatch.setattr(
        config,
        "ALLOWED_AUTHORITIES",
        ("testserver:80", "testserver:443"),
    )


@pytest.fixture(autouse=True)
def bootstrap_enabled_for_unrelated_tests(monkeypatch):
    """Keep legacy feature tests focused on their own contract.

    Production HTTP bootstrap now requires a one-time credential. Hundreds of
    tests create an administrator only as setup for an unrelated behavior, so
    the test client adds a fixed synthetic credential to ``POST /users`` when a
    test did not provide one. This still exercises the production matcher and
    cross-layer middleware. ``test_bootstrap_auth`` overrides this fixture so it
    can exercise missing, wrong, malformed, and duplicate headers directly.
    """
    monkeypatch.setattr(config, "BOOTSTRAP_TOKEN", _TEST_BOOTSTRAP_TOKEN)
    monkeypatch.setattr(config, "BOOTSTRAP_PASSWORD_REQUIRED", False)
    original_request = TestClient.request

    def request_with_bootstrap(self, method, url, **kwargs):
        if method.upper() == "POST" and httpx.URL(url).path == "/users":
            headers = httpx.Headers(kwargs.get("headers"))
            if users_api.BOOTSTRAP_TOKEN_HEADER not in headers:
                headers[users_api.BOOTSTRAP_TOKEN_HEADER] = _TEST_BOOTSTRAP_TOKEN
                kwargs["headers"] = headers
        return original_request(self, method, url, **kwargs)

    monkeypatch.setattr(TestClient, "request", request_with_bootstrap)


def _restore_system_clock() -> bool:
    leaked = app_clock.replaced()
    if leaked:
        app_clock._source = app_clock._system
    return leaked


@pytest.fixture(autouse=True)
def the_system_clock_between_tests():
    """No test starts or ends with the app's clock replaced (G6).

    The ``clock`` fixture puts the system clock back itself; this catches
    anything else that replaced it, restores it, and fails the test that did,
    so a frozen clock can never reach the next test in the worker. It reads
    the clock module alone (as ``support.restore_system_clock`` does), so this
    file loads on its own, as ``test_suite_memory`` runs it."""
    assert not _restore_system_clock(), (
        "the app's clock was already replaced when this test started"
    )
    yield
    if _restore_system_clock():
        pytest.fail(
            "this test left the app's clock replaced; use the `clock` fixture, "
            "which puts the system clock back"
        )


@pytest.fixture
def clock():
    """The app's one clock, held still at the current second and moved by hand
    (``support.AppClock``): ``clock.advance(minutes=31)`` and
    ``support.lapse_lease(clock, db_file, issue_id)`` pass time without a
    sleep or a write. Request it before the app: a connection opened earlier
    keeps SQLite's own ``datetime('now')`` (see ``athena.core.clock``)."""
    from support import AppClock

    manual = AppClock(datetime.now(UTC).replace(microsecond=0))
    app_clock._source = manual.now
    try:
        yield manual
    finally:
        app_clock._source = app_clock._system


@pytest.fixture(autouse=True)
def trust_actor_header_enabled(monkeypatch):
    monkeypatch.setattr(config, "TRUST_ACTOR_HEADER", True)


@pytest.fixture(autouse=True)
def webhook_delivery_disabled(monkeypatch):
    # The webhook delivery loop makes real outbound HTTP requests on a timer. Tests
    # must not spawn it (it would fire against whatever URL a test registers); they
    # drive webhooks.deliver_pending directly with a stub poster instead. A test that
    # specifically wants the live loop can flip this back on.
    monkeypatch.setattr(config, "WEBHOOK_DELIVERY_ENABLED", False)


@pytest.fixture(autouse=True)
def automation_loop_disabled(monkeypatch):
    # The automation engine runs a background loop that fires rule actions on a timer.
    # Tests must not spawn it (it would act on issues mid-test, non-deterministically);
    # they drive automation.run_pass / process_pending directly. Flip back on for a test
    # that specifically wants the live loop.
    monkeypatch.setattr(config, "AUTOMATION_ENABLED", False)


@pytest.fixture(autouse=True)
def parked_subsystems_served(monkeypatch):
    # Five subsystems are parked by default (operator specification O3.1): their
    # routes answer 410 and their tools leave the listing. The code and tables
    # stay for a review cycle, so the suite keeps testing them, served again as
    # ATHENA_UNPARK=all serves them. tests/test_parked.py sets it back to the
    # default to test what a fresh install does.
    monkeypatch.setattr(config, "UNPARK", "all")


@pytest.fixture(autouse=True)
def isolated_attachment_dir(tmp_path, monkeypatch):
    # Attachments write blobs to config.ATTACH_DIR; point it at a per-test temp dir
    # so uploads never land in the repo and tests can't see each other's files.
    monkeypatch.setattr(config, "ATTACH_DIR", tmp_path / "attachments")


@pytest.fixture
def migration_inventory_through(tmp_path, monkeypatch):
    """Expose one real, contiguous historical migration inventory to a test."""
    source = db.MIGRATIONS_DIR

    def limit(last_version: str):
        destination = tmp_path / "migration-inventory"
        destination.mkdir()
        for migration in sorted(source.glob("*.sql")):
            if migration.name <= last_version:
                (destination / migration.name).write_bytes(migration.read_bytes())
        monkeypatch.setattr(db, "MIGRATIONS_DIR", destination)
        return destination

    return limit


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    # Production PBKDF2 cost is deliberately expensive (600k iterations ≈ 200ms);
    # hundreds of tests create users and log in, so run the suite at a cheap cost.
    # The hash FORMAT and verify/rehash logic are identical at any count, and the
    # policy itself (600k, needs_rehash, dummy_verify cost parity) is covered by
    # dedicated tests that pin explicit iteration values.
    monkeypatch.setattr(passwords, "_ITERATIONS", 2_000)


# --- generative testing ------------------------------------------------------
#
# Hypothesis is configured once, here, so every property test in the suite runs
# under the same contract rather than restating settings per module.
#
# `derandomize=True` is the load-bearing one. A property test that picks fresh
# random inputs each run is a test that can fail on a commit which changed nothing
# — the worst kind of red build, because the honest response ("re-run it") is
# indistinguishable from ignoring a real regression. Derandomized, the inputs are a
# deterministic function of the test, so a failure is reproducible and a green run
# means the same thing twice.
#
# `database=None` for the same reason at a different layer: Hypothesis's example
# database would otherwise make a run depend on files left by an earlier run, which
# under `pytest -n 4` are also being written by three other processes.
hypothesis.settings.register_profile(
    "athena",
    max_examples=200,
    derandomize=True,
    database=None,
    deadline=None,  # a first-call import or SQLite page fault is not a failure
    suppress_health_check=[hypothesis.HealthCheck.function_scoped_fixture],
)
hypothesis.settings.load_profile("athena")
