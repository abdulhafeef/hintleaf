import json
from threading import Event, Thread

import pytest

from hintleaf import sync
from hintleaf.cli import main
from hintleaf.storage.database import database, location
from hintleaf.storage.indexer import indexed_search, refresh
from hintleaf.storage.ranked import ranked_search


def once():
    sync.watch(Event(), interval=0.01, settle=0.01, once=True)


def test_offline_bulk_and_moves(folder, tmp_path):
    other = tmp_path / "metadata"
    other.mkdir()
    refresh(folder, content=True)
    refresh(other)
    child = folder / "sub"
    child.mkdir()
    for i in range(120):
        (child / f"lecture{i}.txt").write_text("old")
    for temp in ("sample.part", "sample.crdownload", "~$sample.docx", "sample.tmp"):
        (folder / temp).touch()
    once()
    assert indexed_search("lecture").total == 120
    assert (
        indexed_search("sample", extensions=["part", "crdownload", "tmp", "docx"]).total
        == 0
    )
    new = child.rename(folder / "renamed")
    saved = new / "lecture1.txt"
    for i in range(20):
        saved.write_text(str(i))
    temp = new / "edit.tmp"
    temp.write_text("replacement")
    temp.replace(saved)
    once()
    assert ranked_search("replacement").total == 1
    saved.rename(other / "ಕನ್ನಡ.txt")
    (new / "lecture2.txt").unlink()
    once()
    assert indexed_search("ಕನ್ನಡ").total == 1
    assert not ranked_search("replacement", scope="document").hits
    assert ranked_search("old", scope="document").total == 118


def test_deferral_and_retry(folder, monkeypatch):
    refresh(folder)
    original = sync.snapshot
    calls = []

    def changing(stop):
        calls.append(1)
        if len(calls) == 2:
            (folder / "later").touch()
        return original(stop)

    monkeypatch.setattr(sync, "snapshot", changing)
    once()
    assert len(calls) == 4 and indexed_search("later").total == 1
    folder.rename(folder.with_name("offline"))
    with pytest.raises(OSError):
        once()
    assert indexed_search("later").unavailable == 1


def test_foreground_periodic_and_shutdown(folder):
    refresh(folder)
    stop = Event()
    notices = []

    def observed(message):
        notices.append(message)
        if len(notices) == 2:
            stop.set()

    worker = Thread(
        target=sync.watch,
        args=(stop,),
        kwargs={"interval": 0.02, "settle": 0.01, "period": 0.05, "notify": observed},
    )
    worker.start()
    worker.join(timeout=5)
    stop.set()
    worker.join(timeout=2)
    assert not worker.is_alive()
    assert len(notices) == 2 and all("Synchronized" in n for n in notices)


def test_writer_snapshot_and_racing_change(folder):
    root = folder.resolve()
    path = root / "a.txt"
    path.write_text("before")
    refresh(root, content=True)
    with database(location(), write=True) as db:
        db.execute("DELETE FROM roots")
        assert ranked_search("before").total == 1
        db.rollback()
    previous = sync.snapshot(Event())
    path.write_text("after")
    with pytest.raises(BlockingIOError):
        refresh(expected=previous)
    assert ranked_search("before").unavailable == 1
    once()
    assert ranked_search("after").total == 1


def test_cli_watch_and_json(folder, capsys):
    refresh(folder, content=True)
    (folder / "notes.md").write_text("# ಕನ್ನಡ AI\nexample")
    assert main(["watch", "--once", "--settle", ".01"]) == 0
    capsys.readouterr()
    assert main(["search", "ಕನ್ನಡ", "--scope", "combined", "--json"]) == 0
    hit = json.loads(capsys.readouterr().out)["hits"][0]
    assert hit["hierarchy"] == ["ಕನ್ನಡ AI"] and hit["availability"] == "available"
    assert main(["search", "ಕನ್ನಡ", "--scope", "heading", "--highlight"]) == 0
    assert "[ಕನ್ನಡ]" in capsys.readouterr().out
    assert main(["watch", "--interval", "0"]) == 1


def test_continuous_poll_detects_late_arrival_and_case_change(folder):
    root = folder.resolve()
    refresh(root)
    count = 0
    stop = Event()

    def observe(message):
        nonlocal count
        count += 1
        if count == 1:
            (root / "Initial.txt").touch()
        elif count == 2:
            (root / "Initial.txt").rename(root / "INITIAL.txt")
        else:
            stop.set()

    from threading import Timer

    deadline = Timer(5, stop.set)
    deadline.start()
    try:
        sync.watch(stop, interval=0.01, period=30, settle=0.01, notify=observe)
    finally:
        deadline.cancel()
        deadline.join()
    assert count == 3 and indexed_search("initial").hits[0].file.name == "INITIAL.txt"


def test_file_changes_during_watched_extraction(folder, monkeypatch):
    from hintleaf.storage import content

    path = folder / "item.md"
    path.write_text("start")
    refresh(folder, content=True)
    path.write_text("middle")
    original = content.extract

    def change(*args):
        path.write_text("end")
        return original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(content, "extract", change)
        with pytest.raises(BlockingIOError):
            refresh(expected=sync.snapshot(Event()))
    assert ranked_search("start").unavailable == 1
    assert ranked_search("middle").total == 0
    once()
    assert ranked_search("end").total == 1
