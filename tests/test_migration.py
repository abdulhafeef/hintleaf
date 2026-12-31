import sqlite3
from importlib import import_module

import pytest

from hintleaf.storage.database import SCHEMA, database
from hintleaf.storage.indexer import refresh
from hintleaf.storage.ranked import ranked_search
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
    with pytest.raises(ValueError, match="refresh"):
        ranked_search("test")
    refresh()
    with database(index_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert [
            r[0] for r in db.execute("SELECT content FROM roots ORDER BY root")
        ] == [1, 0]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_legacy_passages_preserved(folder, index_path, monkeypatch):
    from hintleaf.storage import content

    (folder / "m.md").write_text("# Existing")
    refresh(folder, content=True)
    with database(index_path, write=True) as db:
        for command in (
            "DROP TABLE history",
            "DROP TABLE tracking",
            "ALTER TABLE passages DROP COLUMN level",
            "ALTER TABLE passages DROP COLUMN heading",
            "PRAGMA user_version=1",
        ):
            db.execute(command)
    monkeypatch.setattr(
        content, "extract", lambda *_: pytest.fail("unnecessary extraction")
    )
    assert content.content_search("existing").total == 1
    refresh()
    assert ranked_search("existing", scope="heading").total == 1
