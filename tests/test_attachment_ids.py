"""An attachment id, once issued, is never issued again (migration 0101).

attachments.id was a plain INTEGER PRIMARY KEY: deleting the newest attachment
let the next upload take its id, and every body still naming the deleted file
showed the new one. The migration makes the key AUTOINCREMENT and starts the
sequence above every id that exists and every id a stored body names.
"""

from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient
import pytest

from athena import config
from athena.aegis import issues
from athena.core import db, users
from support import ADMIN, bootstrap, make_app

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff"
    b"\xff?\x00\x05\xfe\x02\xfe\xa75\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _mine():
    (found,) = db.MIGRATIONS_DIR.glob("*_attachment_ids_never_reused.sql")
    return found


@pytest.fixture
def before_the_migration(tmp_path, monkeypatch):
    """Point the runner at the migrations before this one; return the directory
    that also holds it. Neither depends on its number or on it being newest."""
    source = db.MIGRATIONS_DIR
    mine = _mine()
    through = tmp_path / "through"
    before = tmp_path / "before"
    through.mkdir()
    before.mkdir()
    for migration in sorted(source.glob("*.sql")):
        if migration.name <= mine.name:
            (through / migration.name).write_bytes(migration.read_bytes())
        if migration.name < mine.name:
            (before / migration.name).write_bytes(migration.read_bytes())
    monkeypatch.setattr(db, "MIGRATIONS_DIR", before)
    return through


def _attach(conn: sqlite3.Connection, n: int) -> int:
    return conn.execute(
        "INSERT INTO attachments (target_kind, target_id, filename, content_type,"
        " byte_size, sha256, stored_name, uploaded_by)"
        " VALUES ('issue', 1, ?, 'text/plain', 1, 'x', ?, 1)",
        (f"f{n}.txt", f"stored-{n}"),
    ).lastrowid


def test_an_upgrade_starts_above_every_id_present_or_named(
    tmp_path, monkeypatch, before_the_migration
):
    conn = db.connect(tmp_path / "old.db")
    try:
        db.migrate(conn)
        users.create_user(conn, email="a@e.com", name="A", role="admin", commit=True)
        issues.create_issue(conn, title="host", body="", created_by=1, commit=True)
        for n in (1, 2, 3, 4, 5):
            _attach(conn, n)
        # The newest two were deleted; a page still shows the fifth, and an
        # issue body carries a number no attachment ever had.
        conn.execute("DELETE FROM attachments WHERE id IN (4, 5)")
        issues.create_issue(
            conn,
            title="Screenshot",
            body="See ![shot](/attachments/5) and /attachments/99999999999999.",
            created_by=1,
            commit=True,
        )
        conn.commit()
        # Before the migration, the next upload took the deleted id back.
        assert _attach(conn, 6) == 4
        conn.rollback()

        monkeypatch.setattr(db, "MIGRATIONS_DIR", before_the_migration)
        assert db.migrate(conn) == [_mine().name]
        assert [r["id"] for r in conn.execute("SELECT id FROM attachments")] == [
            1,
            2,
            3,
        ]
        assert _attach(conn, 7) == 6
        conn.execute("DELETE FROM attachments WHERE id = 6")
        assert _attach(conn, 8) == 7
        conn.rollback()
    finally:
        conn.close()


def test_an_upgrade_with_no_attachments_and_no_references_starts_at_one(
    tmp_path, monkeypatch, before_the_migration
):
    conn = db.connect(tmp_path / "empty.db")
    try:
        db.migrate(conn)
        monkeypatch.setattr(db, "MIGRATIONS_DIR", before_the_migration)
        db.migrate(conn)
        users.create_user(conn, email="a@e.com", name="A", role="admin", commit=True)
        assert _attach(conn, 1) == 1
    finally:
        conn.close()


def test_the_rebuilt_table_keeps_its_index_and_its_authority_trigger(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    try:
        db.migrate(conn)
        objects = {
            row["name"]: row["sql"]
            for row in conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE tbl_name = 'attachments'"
            )
        }
        assert "AUTOINCREMENT" in objects["attachments"]
        assert "idx_attachments_target" in objects
        assert "idempotency_authz_attachment_authority_changed" in objects
        users.create_user(conn, email="a@e.com", name="A", role="admin", commit=True)
        attachment = _attach(conn, 1)
        before = conn.execute(
            "SELECT revision FROM idempotency_authorization_state"
        ).fetchone()["revision"]
        conn.execute("UPDATE attachments SET target_id = 2 WHERE id = ?", (attachment,))
        after = conn.execute(
            "SELECT revision FROM idempotency_authorization_state"
        ).fetchone()["revision"]
        assert after == before + 1
    finally:
        conn.close()


def test_a_deleted_newest_attachment_id_is_never_issued_again(tmp_path, monkeypatch):
    attach = tmp_path / "attach"
    attach.mkdir()
    monkeypatch.setattr(config, "ATTACH_DIR", str(attach))
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
        issue = client.post("/issues", json={"title": "host"}, headers=ADMIN).json()

        def upload(name: str) -> int:
            stored = client.post(
                f"/issues/{issue['id']}/attachments",
                files={"file": (name, PNG, "image/png")},
                headers=ADMIN,
            )
            assert stored.status_code == 201, stored.text
            return stored.json()["id"]

        upload("first.png")
        newest = upload("second.png")
        assert client.delete(f"/attachments/{newest}", headers=ADMIN).status_code in (
            200,
            204,
        )
        assert client.get(f"/attachments/{newest}", headers=ADMIN).status_code == 404
        again = upload("third.png")
        assert again == newest + 1
        # A body that named the deleted file still names nothing.
        assert client.get(f"/attachments/{newest}", headers=ADMIN).status_code == 404
