import os
import sys
from pathlib import Path
from threading import Event

import pytest

from hintleaf.core.scanner import scan


def test_empty(tmp_path):
    assert scan([]).directories == 0
    with pytest.raises(ValueError):
        scan([""])
    result = scan([tmp_path])
    assert result.directories == 1
    assert result.discovered == 0
    assert not result.errors


def test_roots_names_and_metadata(tmp_path):
    left = tmp_path / "one space" / "ಕನ್ನಡ"
    right = tmp_path / "résumé"
    left.mkdir(parents=True)
    right.mkdir()
    paths = [folder / "ನಮಸ್ಕಾರ #1 & (2).TXT" for folder in (left, right)]
    for path in paths:
        path.write_bytes(b"abc")
    result = scan([left.parent, right])
    assert result.directories == 3
    assert {f.path for f in result.files} == set(paths)
    for f in result.files:
        assert f.name == paths[0].name
        assert f.extension == ".TXT"
        assert f.parent == f.path.parent
        assert f.size == 3
        assert f.mtime_ns == f.path.stat().st_mtime_ns


@pytest.mark.parametrize("reverse", [True, False])
def test_overlaps(tmp_path, reverse):
    child = tmp_path / "child"
    child.mkdir()
    (child / "empty").touch()
    roots = [tmp_path, tmp_path, child]
    result = scan(roots[::-1] if reverse else roots)
    assert result.directories == 2
    assert result.repeated_directories == 2
    assert result.discovered == 1
    assert result.files[0].size == 0


def test_filters(tmp_path):
    for name in ("keep.TXT", "notes.md", ".secret.txt", "ignore.txt", "pic.png"):
        (tmp_path / name).touch()
    for name in ("build", ".private"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "other.txt").touch()
    result = scan([tmp_path], exclude=["build", "ign*"], extensions=["txt", ".MD"])
    assert {f.name for f in result.files} == {"keep.TXT", "notes.md"}
    assert result.skipped_directories == 2
    assert result.skipped_files == 3
    assert len(scan([tmp_path], include_hidden=True).files) == 7


def test_invalid_roots_do_not_stop_scan(tmp_path):
    file = tmp_path / "ok"
    file.touch()
    result = scan([file, tmp_path, tmp_path / "missing"])
    assert len(result.errors) == 2
    assert result.files[0].path == file


def test_denied_directory(tmp_path, monkeypatch):
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    (tmp_path / "ok").touch()
    original = os.scandir

    def guarded(path):
        if path == blocked:
            raise PermissionError("denied")
        return original(path)

    monkeypatch.setattr(os, "scandir", guarded)
    result = scan([tmp_path])
    assert result.errors[0].path == blocked
    assert result.discovered == 1


def test_vanishing_file(tmp_path, monkeypatch):
    file = tmp_path / "gone"
    file.touch()
    original = Path.lstat

    def disappear(path):
        if path == file:
            path.unlink()
        return original(path)

    monkeypatch.setattr(Path, "lstat", disappear)
    result = scan([tmp_path])
    assert result.skipped_files == 1
    assert result.errors[0].path == file


def test_link_cycle_and_external_target(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.touch()
    try:
        (root / "loop").symlink_to(root, target_is_directory=True)
        (root / "link").symlink_to(outside)
    except OSError as exc:
        pytest.skip(str(exc))
    result = scan([root, root / "loop"])
    assert result.skipped_links == 3
    assert not result.files


def test_cancel_during_scan(tmp_path, monkeypatch):
    for i in range(10):
        (tmp_path / str(i)).touch()
    stop = Event()
    original = Path.lstat

    def interrupt(path):
        if path.parent == tmp_path:
            stop.set()
        return original(path)

    monkeypatch.setattr(Path, "lstat", interrupt)
    result = scan([tmp_path], cancel=stop)
    assert result.cancelled
    assert result.discovered == 1


@pytest.mark.skipif(os.name == "nt", reason="Windows path length varies")
def test_deep_tree(tmp_path):
    # Remove bottom-up so pytest cleanup needn't recurse through this tree.
    path = tmp_path
    try:
        # Darwin limits the byte length of the entire path (usually 1024).
        depth = (
            (960 - len(os.fsencode(tmp_path))) // 2
            if sys.platform == "darwin"
            else 1050
        )
        assert depth > 0
        for _ in range(depth):
            child = path / "d"
            child.mkdir()
            path = child
        assert scan([tmp_path]).directories == depth + 1
    finally:
        while path != tmp_path:
            path.rmdir()
            path = path.parent
