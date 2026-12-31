"""Lifecycle cases that cross discovery, reconciliation and retrieval."""

import os
import sqlite3
from pathlib import Path

import pytest

from hintleaf.cli import main
from hintleaf.storage import content, indexer
from hintleaf.storage.content import content_search
from hintleaf.storage.database import database, location
from hintleaf.storage.indexer import indexed_search, refresh, remove


def snapshot():
    with database(location()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return {
            table: [tuple(row) for row in db.execute(f"SELECT * FROM {table}")]
            for table in (
                "roots",
                "files",
                "membership",
                "documents",
                "passages",
                "terms",
            )
        }


def test_moves_and_deletions(folder, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    first = folder / "old"
    first.mkdir()
    refresh(folder, content=True)
    refresh(other)
    source = first / "first.txt"
    source.write_text("confidential")
    assert not indexed_search("first").hits
    refresh()
    renamed = first.rename(folder / "new") / source.name
    assert content_search("confidential").unavailable == 1
    refresh()
    assert content_search("confidential").hits[0].file.path == renamed
    moved = renamed.rename(other / "second.txt")
    assert not content_search("confidential").hits
    refresh()
    assert not snapshot()["terms"]
    assert indexed_search("second").hits[0].file.path == moved
    moved.unlink()
    other.rmdir()
    with pytest.raises(OSError):
        refresh()
    assert len(snapshot()["files"]) == 1


@pytest.mark.parametrize("rebuild", [False, True])
def test_disconnected_submount(folder, rebuild):
    mounted = folder / "disk"
    mounted.mkdir()
    file = mounted / "memo.txt"
    file.write_text("preserve")
    refresh(folder, content=True)
    # Simulate the device numbers recorded while the volume was present.
    with database(location(), write=True) as db:
        db.execute("UPDATE files SET identity=?", (f"{folder.stat().st_dev + 1}:42",))
    before = snapshot()
    file.unlink()
    with pytest.raises(OSError, match="Storage unavailable"):
        refresh(rebuild=rebuild)
    assert snapshot() == before
    assert not content_search("preserve").hits


def test_volume_changes_mid_refresh(folder, monkeypatch):
    file = folder / "a.txt"
    file.write_text("existing")
    refresh(folder, content=True)
    before = snapshot()
    nested = folder / "mount"
    nested.mkdir()
    monkeypatch.setattr(
        indexer, "_nested_storage", lambda *args: {(nested, folder.stat().st_dev)}
    )
    original = Path.lstat

    def denied(path):
        if path == nested:
            raise PermissionError
        return original(path)

    prune = indexer._prune

    def fail_after_write(db):
        prune(db)
        monkeypatch.setattr(Path, "lstat", denied)

    monkeypatch.setattr(indexer, "_prune", fail_after_write)
    file.unlink()
    with pytest.raises(PermissionError):
        refresh()
    assert snapshot() == before


def test_parent_redirect_cannot_remove_another_root(folder, tmp_path):
    child = folder / "child"
    child.mkdir()
    other = tmp_path / "other"
    target = other / "child"
    target.mkdir(parents=True)
    refresh(child)
    refresh(target)
    folder.rename(tmp_path / "old")
    try:
        folder.symlink_to(other, target_is_directory=True)
    except OSError as exc:
        pytest.skip(str(exc))
    remove(child)
    with database(location()) as db:
        assert [r[0] for r in db.execute("SELECT root FROM roots")] == [str(target)]


def test_hash_reuse_is_scoped_to_one_query(folder, monkeypatch):
    a = folder / "a.txt"
    a.write_text("same")
    b = folder / "b.txt"
    try:
        b.hardlink_to(a)
    except OSError as exc:
        pytest.skip(str(exc))
    (folder / "independent.txt").write_text("same")
    refresh(folder, content=True)
    original = content.fingerprint
    calls = []

    def counted(file, stop):
        calls.append(file.path)
        return original(file, stop)

    monkeypatch.setattr(content, "fingerprint", counted)
    assert content_search("same").total == 3
    assert len(calls) == 2
    access = os.access
    monkeypatch.setattr(os, "access", lambda p, m: p != b and access(p, m))
    result = content_search("same")
    assert result.total == 2 and result.unavailable == 1 and len(calls) == 4
    assert indexed_search("b").unavailable == 1
    a.write_text("edit")
    assert content_search("same").total == 1
    monkeypatch.setattr(os, "access", access)
    refresh()
    assert content_search("edit").total == 2
    assert len(snapshot()["documents"]) == 2


def test_fts_revocation_and_permissions(folder, tmp_path, index_path):
    other = tmp_path / "other"
    other.mkdir()
    for root in [folder, other]:
        (root / "same.txt").write_text("recall")
        refresh(root, content=True)
    refresh(folder)
    assert [h.file.path for h in content_search("recall").hits] == [other / "same.txt"]
    remove(other)
    assert not snapshot()["terms"]
    with database(location()) as db:
        assert not db.execute(
            "SELECT rowid FROM terms WHERE terms MATCH 'recall'"
        ).fetchall()
    if os.name == "posix":
        assert index_path.parent.stat().st_mode & 0o077 == 0
        index_path.chmod(0o644)
        with pytest.raises(PermissionError):
            refresh()


def test_unreadable_copy_and_failed_write(folder, monkeypatch):
    a = folder / "a.txt"
    a.write_text("previous")
    refresh(folder, content=True)
    before = snapshot()
    a.write_text("replacement")
    original = content._store

    def fail(*args):
        original(*args)
        raise sqlite3.OperationalError("simulated write error")

    monkeypatch.setattr(content, "_store", fail)
    with pytest.raises(sqlite3.OperationalError):
        refresh()
    assert snapshot() == before
    assert not content_search("previous").hits
    monkeypatch.setattr(content, "_store", original)
    reader = Path.open

    def denied(path, *args, **kwargs):
        if path == a:
            raise PermissionError
        return reader(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    refresh()
    assert not snapshot()["terms"]
    assert snapshot()["files"][0][-1] == "Read failed"


def test_nonpersistent_commands_and_unsafe_links(folder, index_path):
    (folder / "doc.txt").touch()
    assert main(["search", "doc", "--root", str(folder)]) == 0
    assert not index_path.exists()
    refresh(folder)
    sidecar = index_path.with_name(index_path.name + "-journal")
    try:
        sidecar.symlink_to(folder / "doc.txt")
    except OSError as exc:
        pytest.skip(str(exc))
    with pytest.raises(ValueError, match="sidecars"):
        refresh()
    assert (folder / "doc.txt").stat().st_size == 0
