import os
import subprocess
import sys

import pytest

from hintleaf.storage import content
from hintleaf.storage.content import content_search
from hintleaf.storage.database import database, location
from hintleaf.storage.indexer import indexed_search, refresh, remove


def counts():
    with database(location()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return tuple(
            db.execute(
                "SELECT (SELECT count(*) FROM documents),"
                "(SELECT count(*) FROM passages),(SELECT count(*) FROM terms)"
            ).fetchone()
        )


def test_privacy_and_preservation(folder, tmp_path):
    private = tmp_path / "metadata"
    private.mkdir()
    a = folder / "a.txt"
    b = private / "b.txt"
    for p in (a, b):
        p.write_text("Secret project")
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (a, b)]
    refresh(private)
    with pytest.raises(ValueError):
        content_search("secret")
    refresh(folder, content=True)
    assert [hit.file.path for hit in content_search("secret").hits] == [a]
    assert indexed_search("b").total == 1
    remove(folder)
    assert counts() == (0, 0, 0)
    assert before == [(p.read_bytes(), p.stat().st_mtime_ns) for p in (a, b)]


def test_overlap_downgrade(folder):
    child = folder / "child"
    child.mkdir()
    (child / "a.txt").write_text("project")
    refresh(folder)
    refresh(child, content=True)
    assert content_search("project").total == 1
    remove(child)
    assert counts() == (0, 0, 0) and indexed_search("a").total == 1
    refresh(folder, content=True)
    refresh(folder)
    assert counts() == (0, 0, 0)


def test_versions(folder, monkeypatch):
    a = folder / "original.txt"
    b = folder / "copy.md"
    for file in [a, b]:
        file.write_text("same")
    refresh(folder, content=True)
    assert counts() == (1, 1, 1)
    assert content_search("same").total == 2
    with monkeypatch.context() as patch:
        patch.setattr(content, "extract", lambda *_: pytest.fail("Repeated extraction"))
        refresh()
    old = b.stat()
    b.write_text("diff")
    os.utime(b, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert content_search("same").total == 1
    refresh()
    assert counts() == (2, 2, 2)
    assert content_search("diff").hits[0].file.path == b
    a.unlink()
    assert content_search("same").unavailable == 1
    refresh()
    assert counts() == (1, 1, 1)
    refresh(rebuild=True)
    assert counts() == (1, 1, 1)


def test_changed_during_extraction(folder, monkeypatch):
    a = folder / "a.txt"
    a.write_text("old")
    original = content.extract

    def modify(*args):
        a.write_text("new source")
        return original(*args)

    monkeypatch.setattr(content, "extract", modify)
    refresh(folder, content=True)
    assert counts() == (0, 0, 0)
    assert content_search("old").total == 0


def test_excerpt_and_punctuation(folder):
    text = (
        "Beginning "
        + "ಕನ್ನಡ " * 200
        + "Cafe\u0301 File System C++ AND OR NOT NEAR"
        + " end" * 100
    )
    (folder / "a.TXT").write_text(text)
    refresh(folder, content=True)
    for query in ('"Café File System"', "ಕನ್ನಡ", "C++", "AND OR NOT", "NEAR", "*AND*"):
        assert content_search(query).total == 1
    for query in ("C#", "C", "File OR absent", "' OR 1=1"):
        assert not content_search(query).hits
    snippet = content_search("café file").hits[0].excerpts[0][1]
    assert "Beginning" not in snippet and "Cafe\u0301 File" in snippet
    assert snippet.startswith("…ಕನ್ನಡ")


def test_bad_and_good_sources(folder):
    (folder / "a.txt").write_bytes(b"\xff")
    (folder / "b.txt").write_text("working")
    (folder / "c.unsupported").write_text("working")
    refresh(folder, content=True)
    assert content_search("working").total == 1
    assert counts() == (2, 1, 1)


def test_fts_missing(folder, monkeypatch):
    refresh(folder)
    monkeypatch.setattr(content, "has_fts", lambda db: False)
    with pytest.raises(ValueError, match="FTS5"):
        refresh(folder, content=True)
    assert indexed_search("something").total == 0


def test_cli_across_processes(folder):
    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "hintleaf", *args],
            text=True,
            capture_output=True,
            check=True,
        )

    a = folder / "cloud.md"
    a.write_text("Heading\nMachine Learning ಕನ್ನಡ")
    run("index", "add", folder, "--content")
    assert "Machine Learning" in run("search", "ಕನ್ನಡ", "--content").stdout
    a.write_text("replacement")
    assert "Machine Learning" not in run("search", "ಕನ್ನಡ", "--content").stdout
    run("index", "refresh")
    assert "replacement" in run("search", "replacement", "--content").stdout


def test_identical_hard_link_is_not_authorization(folder, tmp_path):
    restricted = tmp_path / "metadata"
    restricted.mkdir()
    source = folder / "a.txt"
    source.write_text("classified")
    try:
        (restricted / "b.txt").hardlink_to(source)
    except OSError as exc:
        pytest.skip(str(exc))
    refresh(folder, content=True)
    refresh(restricted)
    assert content_search("classified").total == 1
    remove(folder)
    assert counts() == (0, 0, 0)


def test_redirected_directory(folder, tmp_path):
    child = folder / "child"
    child.mkdir()
    (child / "doc.txt").write_text("do not reveal")
    refresh(folder, content=True)
    moved = child.rename(tmp_path / "outside")
    try:
        child.symlink_to(moved, target_is_directory=True)
    except OSError as exc:
        pytest.skip(str(exc))
    assert not content_search("reveal").hits
    assert not indexed_search("doc").hits


def test_cancel_content_update(folder, monkeypatch):
    from threading import Event

    stop = Event()
    a = folder / "a.txt"
    a.write_text("first")
    refresh(folder, content=True)
    a.write_text("second")
    original = content.extract

    def interrupt(*args):
        stop.set()
        return original(*args)

    monkeypatch.setattr(content, "extract", interrupt)
    with pytest.raises(InterruptedError):
        refresh(cancel=stop)
    assert counts() == (1, 1, 1)
    assert content_search("first").unavailable == 1
    assert not content_search("second").hits


def test_rebuild_reapplies_limits(folder):
    from hintleaf.extraction.models import Limits

    file = folder / "long.txt"
    file.write_text("word " * 200)
    refresh(folder, content=True)
    assert content_search("word").total == 1
    refresh(rebuild=True, limits=Limits(size=50))
    assert counts() == (0, 0, 0)
    assert not content_search("word").hits
    refresh()
    assert content_search("word").total == 1


def test_shared_status(folder, capsys):
    from hintleaf.cli import main

    for name in ["one", "two"]:
        (folder / f"{name}.txt").write_text("word")
    assert main(["index", "add", str(folder), "--content"]) == 0
    assert main(["index", "status"]) == 0
    out = capsys.readouterr().out
    assert "SQLite FTS5: available" in out
    assert "Shared content versions: 1" in out
    assert main(["search", "word", "--content", "--limit", "1"]) == 0
    assert "Matches: 2 | Displayed: 1" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["search", "word", "--root", str(folder), "--content"])


def test_refresh_with_indistinguishable_path_metadata(folder, monkeypatch):
    path = (folder / "copy.txt").resolve()
    path.write_text("first")
    refresh(folder, content=True)
    path.write_text("other")
    # Simulate a filesystem returning identical timestamps for both writes.
    info = path.stat()
    with database(location(), write=True) as db:
        db.execute(
            "UPDATE files SET mtime=?, ctime=? WHERE path=?",
            (info.st_mtime_ns, info.st_ctime_ns, str(path)),
        )
    monkeypatch.setattr(content, "_RECHECK_CONTENT", True)
    assert content_search("first").total == 0
    refresh()
    assert content_search("other").hits[0].file.path == path
    assert counts() == (1, 1, 1)
    monkeypatch.setattr(content, "extract", lambda *_: pytest.fail("cache miss"))
    refresh()
    assert content_search("other").total == 1
