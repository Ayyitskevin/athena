"""``GET /metrics`` (operator specification O4.2): the attention card's counts
in the OpenMetrics format, for a scraper holding the metrics token or an
administrator, and for no one else."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from athena import __version__ as athena_version
from athena import config
from athena.aegis import fleet_attention, metrics_api
from athena.core import db, parked
from athena.main import create_app
from support import ADMIN, bearer, bootstrap, onboard_agent

SCRAPE = "s" * 40


@pytest.fixture
def served(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "METRICS_TOKEN", SCRAPE)
    db_file = tmp_path / "metrics.db"
    with TestClient(create_app(db_file)) as client:
        bootstrap(client)
        yield client, db_file


def _families(text: str) -> dict[str, str]:
    """Each sample line's name and labels, mapped to its value."""
    samples = {}
    for line in text.splitlines():
        if line and not line.startswith("#"):
            name, value = line.rsplit(" ", 1)
            samples[name] = value
    return samples


def test_the_scraper_reads_the_counts_in_openmetrics(served):
    client, db_file = served
    response = client.get("/metrics", headers={"Authorization": f"Bearer {SCRAPE}"})
    assert response.status_code == 200
    assert response.headers["content-type"] == metrics_api.CONTENT_TYPE
    text = response.text
    assert text.endswith("# EOF\n")
    samples = _families(text)

    conn = db.connect(db_file)
    try:
        card = fleet_attention.build_attention(conn)
    finally:
        conn.close()
    for signal in card["signals"]:
        assert samples[f'athena_attention{{signal="{signal["key"]}"}}'] == str(
            signal["count"]
        )
    assert samples["athena_needs_you"] == str(card["total"])
    # The suite serves every subsystem (conftest): each reads 0.
    for name in parked.SUBSYSTEMS:
        assert samples[f'athena_parked{{subsystem="{name}"}}'] == "0"
    assert samples[f'athena_build_info{{version="{athena_version}"}}'] == "1"
    # Every family is typed before its samples.
    for family, kind in (
        ("athena_attention", "gauge"),
        ("athena_needs_you", "gauge"),
        ("athena_parked", "gauge"),
        ("athena_build", "info"),
    ):
        assert f"# TYPE {family} {kind}\n" in text


def test_a_parked_subsystem_reads_one(served, monkeypatch):
    client, _ = served
    monkeypatch.setattr(config, "UNPARK", "")
    samples = _families(client.get("/metrics", headers=ADMIN).text)
    assert {
        name: samples[f'athena_parked{{subsystem="{name}"}}']
        for name in parked.SUBSYSTEMS
    } == {name: "1" for name in parked.SUBSYSTEMS}


def test_only_the_scraper_and_an_administrator_read_it(served):
    client, _ = served
    agent = onboard_agent(client)
    assert client.get("/metrics", headers=ADMIN).status_code == 200
    assert client.get("/metrics").status_code == 401
    assert (
        client.get("/metrics", headers={"Authorization": "Bearer " + "t" * 40})
    ).status_code == 401
    assert client.get("/metrics", headers=bearer(agent)).status_code == 403


def test_the_metrics_token_reads_nothing_else(served):
    client, _ = served
    scraper = {"Authorization": f"Bearer {SCRAPE}"}
    assert client.get("/users/me", headers=scraper).status_code == 401
    assert client.get("/attention/ranking", headers=scraper).status_code == 401


def test_without_a_metrics_token_only_an_administrator_reads_it(served, monkeypatch):
    client, _ = served
    monkeypatch.setattr(config, "METRICS_TOKEN", "")
    assert not metrics_api.scraper(f"Bearer {SCRAPE}")
    assert (
        client.get("/metrics", headers={"Authorization": f"Bearer {SCRAPE}"})
    ).status_code == 401
    assert client.get("/metrics", headers=ADMIN).status_code == 200
    assert not metrics_api.scraper(None)
    assert not metrics_api.scraper(f"Basic {SCRAPE}")
