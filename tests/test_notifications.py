"""Bounded native integration and deterministic notification failures."""

import os
import sqlite3
import struct
import sys
from queue import Queue
from threading import Event, Thread

import pytest

from hintleaf import notifications, sync
from hintleaf.storage import content
from hintleaf.storage.database import database, location
from hintleaf.storage.indexer import edit_sample, refresh, refresh_edit, remove
from hintleaf.storage.ranked import ranked_search


def integrity():
    with database(location()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_overflow_and_untrusted_events(monkeypatch, folder):
    events = notifications.Notifications(False)
    events.folders[1] = folder

    def event(mask, wd=1, name=b"notes.md"):
        return struct.pack("=iIII", wd, mask, 0, len(name)) + name

    change = event(2)
    with monkeypatch.context() as patch:
        data = change + event(8)
        patch.setattr(os, "read", lambda *_: data)
        assert events.isolated_write() == folder / "notes.md"
        for invalid in (
            event(0x4000, -1, b""),
            event(0x80),
            change + event(2, name=b"b"),
            event(2, name=b"../outside"),
            change[:8],
            event(2, 22),
        ):
            data = invalid
            assert events.isolated_write() is None


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux inotify")
def test_native_delivery_and_cleanup(folder):
    events = notifications.Notifications(True)
    try:
        events.subscribe(folder, folder.stat().st_dev)
        if events.fd < 0:
            pytest.skip("Native notifications unavailable here")
        fd = events.fd
        (folder / "first").touch()
        assert events.wait(Event(), 1)
        assert events.isolated_write() is None  # CREATE forces full reconciliation
    finally:
        events.close()
    with pytest.raises(OSError):
        os.fstat(fd)


@pytest.mark.parametrize("polling", [True, False])
def test_edit_then_manual_revocation(folder, polling):
    source = folder / "paper.md"
    source.write_text("# Original")
    refresh(folder, content=True)
    messages = Queue()
    stop = Event()
    worker = Thread(
        target=sync.watch,
        args=(stop,),
        kwargs=dict(
            notify=messages.put, interval=0.04, period=5, settle=0.03, polling=polling
        ),
    )
    worker.start()
    try:
        initial = messages.get(timeout=5)
        assert "Synchronized" in initial
        source.write_text("# Replacement")
        update = messages.get(timeout=5)
        if "inotify" in initial:
            assert "one edited file" in update
        assert ranked_search("Replacement", scope="heading").total == 1
        refresh(folder, content=False)
        source.write_text("# Forbidden")
        assert "Synchronized" in messages.get(timeout=5)
        assert not ranked_search("Forbidden", scope="heading").hits
        with database(location()) as db:
            assert db.execute("SELECT count(*) FROM documents").fetchone()[0] == 0
    finally:
        stop.set()
        worker.join(timeout=3)
    assert not worker.is_alive()
    integrity()


def test_periodic_recovers_silently_missed_event(folder, monkeypatch):
    refresh(folder)
    stop = Event()
    published = []

    class Silent:
        fd = 1

        def __init__(self, enabled):
            pass

        def subscribe(self, *args):
            pass

        def wait(self, stop, timeout):
            return stop.wait(timeout)

        def close(self):
            pass

    monkeypatch.setattr(sync, "Notifications", Silent)

    def observe(message):
        published.append(message)
        if len(published) == 1:
            (folder / "late").touch()
        else:
            stop.set()

    sync.watch(stop, notify=observe, interval=0.02, period=0.05, settle=0.01)
    assert len(published) == 2 and ranked_search("late").total == 1


def test_incremental_guard_and_rollback(folder, monkeypatch):
    p = folder / "a.md"
    p.write_text("# First")
    refresh(folder, content=True)
    p.write_text("# Other")
    with database(location()) as db:
        sample = edit_sample(db, p.resolve())
    assert sample

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(content, "_store", fail)
        with pytest.raises(sqlite3.OperationalError):
            refresh_edit(sample, Event())
    assert ranked_search("First").unavailable == 1
    integrity()
    refresh_edit(sample, Event())
    assert ranked_search("Other").total == 1
    info = p.stat()
    temp = folder / "replacement"
    temp.write_text("# Third")
    os.utime(temp, ns=(info.st_atime_ns, info.st_mtime_ns))
    temp.replace(p)
    assert not ranked_search("Other").hits
    with pytest.raises(BlockingIOError):
        refresh_edit(sample, Event())
    refresh()
    assert ranked_search("Third").total == 1
    remove(folder.resolve())
    with pytest.raises(BlockingIOError):
        refresh_edit(sample, Event())
    integrity()


def test_writer_lock_recovery(folder):
    refresh(folder)
    (folder / "new").touch()
    stop = Event()
    messages = Queue()
    worker = Thread(
        target=sync.watch,
        args=(stop,),
        kwargs=dict(interval=0.05, settle=0.01, notify=messages.put),
    )
    try:
        with database(location(), write=True):
            worker.start()
            assert "deferred" in messages.get(timeout=5)
        assert "Synchronized" in messages.get(timeout=5)
    finally:
        stop.set()
        worker.join(timeout=3)
    assert not worker.is_alive() and ranked_search("new").total == 1
    integrity()


def test_unknown_filesystem_and_forced_polling(folder, monkeypatch):
    monkeypatch.setattr(notifications, "_devices", lambda: set())
    refresh(folder)
    stop = Event()
    notices = []

    def record(message):
        notices.append(message)
        stop.set()

    sync.watch(stop, notify=record, settle=0.01)
    assert "polling" in notices[0]


def test_cancellation_while_editing(folder, monkeypatch):
    source = folder / "plain.txt"
    source.write_text("version one")
    refresh(folder, content=True)
    source.write_text("version two")
    with database(location()) as db:
        sample = edit_sample(db, source.resolve())
    stop = Event()
    store = content._store

    def interrupt(*args):
        result = store(*args)
        stop.set()
        return result

    monkeypatch.setattr(content, "_store", interrupt)
    with pytest.raises(InterruptedError):
        refresh_edit(sample, stop)
    assert ranked_search("one").unavailable == 1
    assert not ranked_search("two").hits
    sync.watch(Event(), once=True, settle=0.01)
    assert ranked_search("two").total == 1
    integrity()
