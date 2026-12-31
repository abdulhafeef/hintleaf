import os
import sqlite3
import subprocess
import sys
from threading import Event

import pytest

from hintleaf.cli import main
from hintleaf.core.models import ScanError
from hintleaf.core.scanner import scan
from hintleaf.search import search
from hintleaf.storage import indexer
from hintleaf.storage.database import database, has_fts, location
from hintleaf.storage.indexer import indexed_search, refresh, remove


def stored():
    with database(location()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return [tuple(r) for r in db.execute("SELECT * FROM files ORDER BY path")]


def test_location(tmp_path, index_path, monkeypatch):
    assert location() == index_path
    if sys.platform.startswith("linux"):
        monkeypatch.delenv("HINTLEAF_INDEX")
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        assert location() == tmp_path / "hintleaf/index.sqlite3"


def test_missing(folder, index_path):
    assert main(["search", "notes"]) == 1
    assert main(["scan", str(folder)]) == 0
    assert not index_path.exists()


def test_refresh(folder, index_path):
    a = folder / "AI notes.TXT"
    a.write_text("abcd")
    refresh(folder)
    first = stored()
    assert len(first) == 1 and first[0][-2:] == (None, None)
    if os.name == "posix":
        assert index_path.stat().st_mode & 0o077 == 0
    with database(index_path) as db:
        assert isinstance(has_fts(db), bool)
        assert db.execute("PRAGMA foreign_keys").fetchone()[0]
    refresh(folder)
    refresh()
    assert stored() == first
    b = folder / "other"
    b.write_text("efgh")
    os.utime(b, ns=(a.stat().st_atime_ns, a.stat().st_mtime_ns))
    b.replace(a)
    assert indexed_search("AI").unavailable == 1
    refresh()
    assert stored() != first
    assert indexed_search("AI").total == 1
    b.mkdir()
    target = a.rename(b / "ಕನ್ನಡ.txt")
    assert indexed_search("AI").total == 0
    refresh()
    assert indexed_search("ಕನ್ನಡ").hits[0].file.path == target
    assert len(stored()) == 1
    target.unlink()
    refresh()
    assert not stored()


def test_overlap_and_parity(folder):
    child = folder / "Deep"
    child.mkdir()
    for p in [child, folder]:
        (p / "Café.PDF").touch()
        refresh(p)
    assert len(stored()) == 2
    assert indexed_search("cafe\u0301") == search(scan([folder]).files, "café")
    remove(folder)
    assert indexed_search("café").total == 1
    refresh(rebuild=True)
    assert len(stored()) == 1
    remove(child)
    assert not stored()


def test_self_exclusion(folder, monkeypatch):
    db = folder / "self.db"
    monkeypatch.setenv("HINTLEAF_INDEX", str(db))
    (folder / "self.db-temp").touch()
    (folder / "normal").touch()
    refresh(folder)
    refresh()
    assert len(stored()) == 1


def test_unavailable_root_and_incomplete_scan(folder, monkeypatch):
    file = folder / "old.txt"
    file.touch()
    refresh(folder)
    first = stored()
    offline = folder.rename(folder.with_name("offline"))
    with pytest.raises(OSError):
        refresh(rebuild=True)
    assert stored() == first
    offline.rename(folder)
    file.unlink()

    def denied(*args, **kwargs):
        result = scan(*args, **kwargs)
        result.errors.append(ScanError(folder, "scan", "denied"))
        return result

    monkeypatch.setattr(indexer, "scan", denied)
    with pytest.raises(OSError, match="Incomplete"):
        refresh()
    assert stored() == first


def test_cancel_during_transaction(folder, monkeypatch):
    (folder / "a").touch()
    refresh(folder)
    first = stored()
    (folder / "b").touch()
    stop = Event()
    original = indexer._prune

    def interrupt(db):
        original(db)
        stop.set()

    monkeypatch.setattr(indexer, "_prune", interrupt)
    with pytest.raises(InterruptedError):
        refresh(cancel=stop)
    assert stored() == first


def test_lock_and_write_failure(folder, monkeypatch):
    (folder / "a").touch()
    refresh(folder)
    first = stored()
    with (
        database(location(), write=True),
        pytest.raises(sqlite3.OperationalError, match="locked"),
    ):
        refresh()

    def fail(db):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(indexer, "_prune", fail)
    with pytest.raises(sqlite3.OperationalError):
        refresh(rebuild=True)
    assert stored() == first


@pytest.mark.parametrize("data", [b"broken database", b""])
def test_corrupt(folder, index_path, data):
    index_path.parent.mkdir()
    index_path.write_bytes(data)
    index_path.chmod(0o600)
    assert main(["index", "add", str(folder)]) == 1
    assert main(["index", "clear", "--yes"]) == 1
    assert index_path.read_bytes() == data


def test_cli_persistence(folder):
    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "hintleaf", *args], capture_output=True, text=True
        )

    (folder / "Cloud.PDF").touch()
    assert run("index", "add", folder).returncode == 0
    assert "Cloud.PDF" in run("search", "cloud", "--ext", "pdf").stdout
    for action in ("refresh", "list", "status", "rebuild"):
        assert "Files: 1" in run("index", action).stdout
    assert run("index", "clear").returncode == 1
    assert stored()
    assert run("index", "remove", folder).returncode == 0
    assert not stored()
    refresh(folder)
    assert run("index", "clear", "--yes").returncode == 0
    assert not stored() and (folder / "Cloud.PDF").exists()


def test_killed_writer(folder):
    (folder / "keep.md").write_text("original")
    refresh(folder)
    before = stored()
    code = """
import os
from hintleaf.storage.database import location,database
with database(location(),write=True) as db:
    db.execute("DELETE FROM files")
    os._exit(9)
"""
    assert subprocess.run([sys.executable, "-c", code]).returncode == 9
    assert stored() == before


def test_wrong_version(folder):
    refresh(folder)
    with database(location(), write=True) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError, match="Unknown"):
        refresh(rebuild=True)


def test_no_sidecar_overwrite(index_path, folder):
    index_path.parent.mkdir()
    journal = index_path.with_name(index_path.name + "-journal")
    journal.write_bytes(b"preserve")
    with pytest.raises(ValueError, match="sidecars"):
        refresh(folder)
    assert journal.read_bytes() == b"preserve"


def test_indexed_search_does_not_rescan(folder, monkeypatch):
    for name in (
        "Cloud Computing Module 4.PDF",
        "Cloud notes.txt",
        "C++ notes.pdf",
        "Straße.md",
        "ಕನ್ನಡ.txt",
        "AI Notes.PDF",
    ):
        (folder / name).touch()
    refresh(folder)
    files = scan([folder]).files
    monkeypatch.setattr(indexer, "scan", lambda *_: pytest.fail("rescanned"))
    for query in (
        "Cloud mod 4",
        "Cloud",
        "C++",
        "STRASSE",
        "ಕನ್ನಡ",
        "ai notes",
        "unseen",
    ):
        assert indexed_search(query) == search(files, query)


def test_explicit_existing_folder(folder, index_path):
    missing = folder / "unavailable"
    assert main(["index", "add", str(missing)]) == 1
    assert not index_path.exists()
    assert main(["index", "add", str(folder), "--max-size", "0"]) == 1
    assert not index_path.exists()
