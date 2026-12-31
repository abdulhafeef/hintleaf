import hashlib
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from hintleaf.core import identity
from hintleaf.core.identity import CHUNK_SIZE, find_duplicates, fingerprint
from hintleaf.core.scanner import scan


def pair(folder, content=b"data"):
    paths = [folder / "a", folder / "b"]
    for path in paths:
        path.write_bytes(content)
    return paths


@pytest.mark.parametrize("content", [b"", b"same bytes"])
def test_rename_modify_delete(tmp_path, content):
    a, b = pair(tmp_path, content)
    c = tmp_path / "third"
    c.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    def copies():
        return find_duplicates(scan([tmp_path]).files).groups

    assert set(copies()[digest]) == {a, b, c}
    b = b.rename(tmp_path / "renamed")
    assert set(copies()[digest]) == {a, b, c}
    b.write_bytes(b"different")
    assert set(copies()[digest]) == {a, c}
    c.unlink()
    assert not copies()


def test_names_are_not_content(tmp_path):
    for name in ("x", "y"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "report").write_text(name)
    (tmp_path / "unique").write_bytes(b"longer")
    report = find_duplicates(scan([tmp_path]).files)
    assert not report.groups
    assert report.hashed == 2


def test_hard_links(tmp_path):
    a, b = pair(tmp_path)
    alias = tmp_path / "alias"
    try:
        alias.hardlink_to(a)
    except OSError as exc:
        pytest.skip(str(exc))
    report = find_duplicates(scan([tmp_path]).files)
    assert report.hashed == 2
    assert len(report.aliases) == 1
    group = next(iter(report.groups.values()))
    assert b in group and len(group) == 2
    b.unlink()
    report = find_duplicates(scan([tmp_path]).files)
    assert not report.groups and report.hashed == 0


def test_deleted_after_scan(tmp_path):
    a, _ = pair(tmp_path)
    files = scan([tmp_path]).files
    a.unlink()
    report = find_duplicates(files)
    assert report.errors[0].path == a
    assert not report.groups


def test_unreadable_candidate(tmp_path, monkeypatch):
    a, _ = pair(tmp_path)
    original = Path.open

    def guarded(path, mode):
        if path == a:
            raise PermissionError("read denied")
        return original(path, mode)

    monkeypatch.setattr(Path, "open", guarded)
    report = find_duplicates(scan([tmp_path]).files)
    assert report.errors[0].path == a
    assert report.hashed == 1
    assert not report.groups


@pytest.mark.parametrize("action", ["measure", "modify", "cancel"])
def test_chunked_reads(tmp_path, monkeypatch, action):
    content = b"x" * (CHUNK_SIZE * 3 + 7)
    pair(tmp_path, content)
    files = scan([tmp_path]).files
    original = Path.open
    stop = Event()
    reads = []

    def observed(path, mode):
        stream = original(path, mode)
        read = stream.read

        def intercepted(size):
            reads.append(size)
            data = read(size)
            if len(reads) == 1:
                if action == "modify":
                    with original(path, "ab") as writer:
                        writer.write(b"changed")
                elif action == "cancel":
                    stop.set()
            return data

        stream.read = intercepted
        return stream

    monkeypatch.setattr(Path, "open", observed)
    if action == "measure":
        assert fingerprint(files[0]) == hashlib.sha256(content).hexdigest()
        assert reads == [CHUNK_SIZE] * 5
    else:
        report = find_duplicates(files, stop)
        assert not report.groups
        if action == "modify":
            assert "changed" in report.errors[0].message
        else:
            assert report.cancelled and len(reads) == 1


def test_deleted_alias(tmp_path):
    a, _ = pair(tmp_path)
    alias = tmp_path / "alias"
    try:
        alias.hardlink_to(a)
    except OSError as exc:
        pytest.skip(str(exc))
    files = scan([tmp_path]).files
    alias.unlink()
    report = find_duplicates(files)
    assert not report.aliases
    assert alias in {error.path for error in report.errors}


def test_first_copy_changes_while_hashing_second(tmp_path, monkeypatch):
    pair(tmp_path)
    files = scan([tmp_path]).files
    original = Path.open

    def change_first(path, mode):
        if path == files[1].path:
            with original(files[0].path, "wb") as writer:
                writer.write(b"new size")
        return original(path, mode)

    monkeypatch.setattr(Path, "open", change_first)
    result = find_duplicates(files)
    assert not result.groups
    assert result.errors[0].operation == "verify"


def test_windows_handle_change_time(tmp_path, monkeypatch):
    path = tmp_path / "notes"
    path.write_bytes(b"notes")
    file = scan([tmp_path]).files[0]
    info = path.stat()
    handle = SimpleNamespace(
        st_mode=info.st_mode,
        st_dev=info.st_dev,
        st_ino=info.st_ino,
        st_size=file.size,
        st_mtime_ns=file.mtime_ns,
        st_birthtime_ns=file.ctime_ns,
        st_ctime_ns=file.ctime_ns + 100,
    )
    monkeypatch.setattr(identity, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(identity, "os", SimpleNamespace(fstat=lambda fd: handle))
    assert fingerprint(file) == hashlib.sha256(b"notes").hexdigest()
    with pytest.raises(OSError, match="changed"), identity.checked_reader(file):
        handle.st_ctime_ns += 100
    handle.st_birthtime_ns += 1
    with pytest.raises(OSError, match="changed"):
        fingerprint(file)
