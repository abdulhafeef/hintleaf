import sqlite3
from importlib import import_module

import pytest

from hintleaf.storage.database import SCHEMA, database
from hintleaf.storage.indexer import refresh
from hintleaf.storage.sources import identity


def legacy(path, folder):
    path.parent.mkdir()
    path.touch(mode=0o600)
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA)
        for root, mode in ((folder, 1), (folder / "sub", 0)):
            root.mkdir(exist_ok=True)
            db.execute(
                "INSERT INTO roots VALUES(?,?,?,1)",
                (str(root.resolve()), identity(root.stat()), mode),
            )
        db.commit()
    finally:
        db.close()


def test_migrate_rollback(index_path, folder, monkeypatch):
    legacy(index_path, folder)
    module = import_module("hintleaf.storage.database")

    def fail(db):
        db.execute("ALTER TABLE passages ADD COLUMN level INTEGER")
        raise sqlite3.OperationalError("simulated full disk")

    with monkeypatch.context() as patch:
        patch.setattr(module, "migrate", fail)
        with pytest.raises(sqlite3.OperationalError):
            refresh()
    with database(index_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert len(db.execute("PRAGMA table_info(passages)").fetchall()) == 7
    refresh()
    with database(index_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert [
            r[0] for r in db.execute("SELECT content FROM roots ORDER BY root")
        ] == [1, 0]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
