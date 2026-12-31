import os
import sys
from datetime import datetime
from urllib.parse import quote

import pytest

from hintleaf.storage import history, trash
from hintleaf.storage.indexer import refresh, remove
from hintleaf.storage.ranked import ranked_search


def test_explicit_retention_and_cleanup(folder):
    folder = folder.resolve()
    p = folder / "a.txt"
    p.write_text("text")
    refresh(folder, content=True)
    p.unlink()
    assert history.entries()[0].state == "missing"
    refresh()
    assert not history.entries()
    history.configure("enable", folder)
    for action in ("clear", "disable", "remove"):
        history.configure("enable", folder)
        p.write_text("secret")
        refresh()
        p.unlink()
        refresh(rebuild=True)
        assert history.entries()[0].path == p
        assert not ranked_search("secret").hits
        if action == "remove":
            remove(folder)
        else:
            history.configure(action, folder)
        assert not history.entries()


def test_move_restore_and_unavailable(folder, monkeypatch):
    folder = folder.resolve()
    p = folder / "old.txt"
    p.write_text("ok")
    refresh(folder)
    history.configure("enable", folder)
    moved = p.rename(folder / "new.txt")
    refresh()
    assert not history.entries()
    with monkeypatch.context() as patch:
        patch.setattr(os, "access", lambda *_: False)
        assert history.entries()[0].state == "permission denied"
    moved.unlink()
    refresh()
    assert history.entries()[0].state == "missing"
    moved.write_text("restored")
    assert not history.entries()
    refresh()
    folder.rename(folder.with_name("away"))
    assert history.entries()[0].state == "storage unavailable"


@pytest.mark.parametrize(
    "item",
    ["../a", "%2E%2E/b", "bad%xy", "a%00b", "folder%2F%2Fa", "folder%2F.%2Fa", ""],
)
def test_bad_path(tmp_path, item):
    with pytest.raises(ValueError):
        trash.parse(
            f"[Trash Info]\nPath={item}\nDeletionDate=2026-01-01T00:00:00".encode(),
            tmp_path,
        )


def test_relative(tmp_path):
    data = b"[Trash Info]\nPath=folder/a%20b\nDeletionDate=2026-01-01T00:00:00"
    assert trash.parse(data, tmp_path)[0] == tmp_path / "folder/a b"
    with pytest.raises(ValueError):
        trash.parse(data.replace(b"2026", b"xxxx"), tmp_path)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="FreeDesktop adapter")
def test_trash(folder, tmp_path, monkeypatch):
    folder = folder.resolve()
    bin = tmp_path / "Trash"
    monkeypatch.setattr(trash, "_locations", lambda parent: [(bin, tmp_path)])
    for sub in ("files", "info"):
        (bin / sub).mkdir(parents=True, mode=0o700)
    bin.chmod(0o700)
    source = folder / "ಕನ್ನಡ test.md"
    source.write_text("# Confidential")
    refresh(folder, content=True)
    history.configure("enable", folder)
    moved = source.rename(bin / "files" / source.name)
    refresh()
    assert not ranked_search("confidential").hits
    detail = bin / "info" / (source.name + ".trashinfo")
    stamp = datetime.now().isoformat(timespec="seconds")
    record = f"[Trash Info]\nPath={quote(str(source))}\nDeletionDate={stamp}"
    for invalid in (
        record.replace("samples", "other"),
        record.replace(stamp, "bad"),
        record.replace(stamp, "2020-01-01T00:00:00"),
    ):
        detail.write_text(invalid)
        assert not history.entries(trash=True)
    detail.write_text(record)
    assert history.entries(trash=True)[0].deletion_date == stamp
    original = moved.rename(bin / "saved")
    moved.write_bytes(original.read_bytes())
    assert not history.entries(trash=True)
    original.rename(source)
    assert not history.entries(trash=True)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XDG Trash")
def test_exclude_nested_trash(folder, monkeypatch):
    from hintleaf.core.scanner import scan

    folder = folder.resolve()
    monkeypatch.setenv("XDG_DATA_HOME", str(folder))
    files = folder / "Trash/files"
    files.mkdir(parents=True)
    (files / "gone.txt").write_text("secret")
    assert not scan([folder], include_hidden=True).files
    assert not scan([files]).files
    refresh(folder, content=True)
    assert not ranked_search("secret").hits
    with pytest.raises(OSError):
        refresh(files, content=True)


def test_trim_overlapping_history(folder):
    folder = folder.resolve()
    child = folder / "child"
    child.mkdir()
    source = child / "item"
    source.touch()
    for root in (folder, child):
        refresh(root)
        history.configure("enable", root)
    source.unlink()
    refresh()
    assert len(history.entries()) == 1
    remove(folder)
    assert history.entries()[0].path == source
    remove(child)
    assert not history.entries()


@pytest.mark.parametrize("key", ["Path", "DeletionDate"])
def test_ambiguous_record(tmp_path, key):
    data = f"[Trash Info]\nPath=a\nDeletionDate=2025-01-01T12:00:00\n{key}=other"
    with pytest.raises(ValueError):
        trash.parse(data.encode(), tmp_path)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="FreeDesktop only")
def test_collisions_reuse_and_revocation(folder, tmp_path, monkeypatch):
    folder = folder.resolve()
    store = tmp_path / "Trash"
    for name in ("info", "files"):
        (store / name).mkdir(parents=True, mode=0o700)
    store.chmod(0o700)
    monkeypatch.setattr(trash, "_locations", lambda parent: [(store, tmp_path)])
    a = folder / "one" / "same.txt"
    b = folder / "two" / a.name
    for f in (a, b):
        f.parent.mkdir()
        f.write_text("expired material")
    refresh(folder, content=True)
    history.configure("enable", folder)
    item = a.rename(store / "files" / a.name)
    collision = b.rename(store / "files" / "same.2.txt")
    refresh()
    assert not history.entries(trash=True)
    meta = store / "info" / "same.txt.trashinfo"
    stamp = datetime.now().isoformat(timespec="seconds")

    def write(path):
        meta.write_text(f"[Trash Info]\nPath={quote(str(path))}\nDeletionDate={stamp}")

    write(b)
    assert not history.entries(trash=True)
    write(a)
    assert [r.path for r in history.entries(trash=True)] == [a]
    assert not ranked_search("expired").hits
    a.write_text("new version")
    assert not history.entries(trash=True)
    refresh()
    a.unlink()
    refresh()
    assert not history.entries(trash=True)
    collision.rename(folder / "elsewhere.txt")
    item.unlink()
    meta.unlink()
    refresh()
    assert ranked_search("expired").total == 1
    a.parent.rmdir()
    assert history.entries()[0].state == "storage unavailable"
    history.configure("disable", folder)
    assert not history.entries()


def test_unsupported_adapter(monkeypatch):
    monkeypatch.setattr(trash, "supported", lambda: False)
    with pytest.raises(ValueError, match="Linux"):
        history.entries(trash=True)
