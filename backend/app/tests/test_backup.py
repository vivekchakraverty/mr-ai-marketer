"""Backups must restore into databases the running app still has open."""
from __future__ import annotations

import sqlite3

import pytest

from app.services import backup


def _rows(path):
    with sqlite3.connect(path) as db:
        return [r[0] for r in db.execute("SELECT v FROM t ORDER BY v")]


@pytest.fixture
def databases(tmp_path, monkeypatch):
    sources = {"app": tmp_path / "app.sqlite3", "website-security": tmp_path / "sitewarden" / "sitewarden.db"}
    for path in sources.values():
        path.parent.mkdir(exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE t (v TEXT)")
            db.execute("INSERT INTO t VALUES ('before')")
    monkeypatch.setattr(backup, "SOURCES", sources)
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path / "backups")
    return sources


def test_restores_while_another_connection_is_open(databases):
    made = backup.create("t")
    holders = [sqlite3.connect(p) for p in databases.values()]
    try:
        for db in holders:
            db.execute("INSERT INTO t VALUES ('after')")
            db.commit()
        result = backup.restore(made["id"])
        assert result["restored"] == ["app", "website-security"]
        # The connection that was open all along sees the restored rows, and so does a new one.
        for db, path in zip(holders, databases.values()):
            assert [r[0] for r in db.execute("SELECT v FROM t")] == ["before"]
            assert _rows(path) == ["before"]
    finally:
        for db in holders:
            db.close()


def test_restores_over_a_damaged_database(databases):
    made = backup.create("t")
    # The safety snapshot cannot read a damaged file either, so call the last step directly.
    databases["app"].write_bytes(b"not a database, " * 64)
    backup._put_back(backup.BACKUP_DIR / made["id"] / "app.sqlite3", databases["app"])
    assert _rows(databases["app"]) == ["before"]


def test_website_security_is_part_of_a_backup():
    assert backup.SOURCES["website-security"].parts[-2:] == ("sitewarden", "sitewarden.db")
