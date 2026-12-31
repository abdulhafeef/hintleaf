"""Foreground filesystem monitoring with one coalesced invalidation and no daemon."""

import math
import sqlite3
from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic

from .core.models import FileInfo
from .core.scanner import scan
from .notifications import Notifications
from .storage.database import database, location
from .storage.indexer import TEMPORARY, edit_sample, refresh, refresh_edit
from .storage.sources import check_cancel, identity


def _roots() -> tuple[Path, ...]:
    index = location()
    roots = []
    with database(index) as db:
        for row in db.execute("SELECT * FROM roots"):
            root = Path(row["root"])
            if (
                root.resolve(strict=True) != root
                or identity(root.lstat()) != row["identity"]
            ):
                raise OSError("Registered folder unavailable or redirected")
            roots.append(root)
    if not roots:
        raise ValueError("Register a folder with hintleaf index add FOLDER first")
    return tuple(roots)


def snapshot(stop: Event, events: Notifications | None = None) -> dict[str, FileInfo]:
    """Refresh always re-reads current registrations under the write lock."""
    index = location().resolve()
    roots = _roots()
    if events:
        events.roots = roots
        if any(index.is_relative_to(root) for root in roots):
            events.close()  # Our own rollback journal would trigger a cycle.
    result = scan(
        roots,
        exclude=TEMPORARY,
        cancel=stop,
        on_directory=events.subscribe if events and events.fd >= 0 else None,
    )
    check_cancel(stop)
    if result.errors or not result.directories:
        raise OSError("Incomplete poll. Check storage and permissions.")
    return {
        str(f.path): f
        for f in result.files
        if f.path != index and not str(f.path).startswith(str(index) + "-")
    }


def _update_edit(events: Notifications, stop: Event, settle: float) -> bool:
    # Coalesce a short editor or rename burst before the first metadata sample.
    if stop.wait(min(settle, 0.075)):
        return False
    path = events.isolated_write()
    if not path:
        return False
    try:
        str(path).encode("utf-8")
        with database(location()) as db:
            sample = edit_sample(db, path)
        if sample is None or stop.wait(settle):
            return False
        # Drain at most one extra batch. A different or ambiguous event
        # invalidates the whole snapshot even if our original file is stable.
        if events.wait(stop, 0.001) and events.isolated_write() != path:
            return False
        refresh_edit(sample, stop)
        return True
    except (FileNotFoundError, UnicodeError):
        return False


def watch(
    stop: Event,
    *,
    interval: float = 5,
    settle: float = 0.5,
    period: float = 300,
    notify: Callable[[str], None] | None = None,
    once: bool = False,
    polling: bool = False,
) -> None:
    """Watch local Linux folders where possible, otherwise sample periodically."""
    if any(
        not math.isfinite(v) or not 0 < v <= 86400 for v in (interval, settle, period)
    ):
        raise ValueError("Polling times must be positive and at most one day")
    prior = None
    due = 0.0
    failures = 0
    while not stop.is_set():
        events = None
        try:
            current = snapshot(stop)
            if current != prior or monotonic() >= due:
                if stop.wait(settle):
                    return
                events = Notifications(not (polling or once))
                # Subscribe before enumerating so changes during refresh queue
                # a new invalidation. Compare two independent stable snapshots.
                second = snapshot(stop, events) if events.fd >= 0 else snapshot(stop)
                if current != second:
                    raise BlockingIOError("Files still changing")
                del second
                refresh(cancel=stop, expected=current)
                due = monotonic() + period
                backend = "inotify" if events.fd >= 0 else "polling"
                if notify:
                    notify(f"Synchronized {len(current)} files ({backend}).")
                if once:
                    return
                if events.fd >= 0:
                    prior = None
                    del current
                    while not stop.is_set() and (left := due - monotonic()) > 0:
                        if events.wait(stop, min(interval, left)):
                            if not _update_edit(events, stop, settle):
                                break
                            if notify:
                                notify("Synchronized one edited file (inotify).")
                        if stop.is_set():
                            break
                        if _roots() != events.roots:
                            break
                    failures = 0
                    continue
                prior = current
            failures = 0
        except InterruptedError:
            if not stop.is_set():
                raise
            return
        except BlockingIOError:
            # A burst racing the first sample needs another quiet window,
            # not an I/O outage backoff lasting several polling intervals.
            failures += 1
            prior = None
            if once and failures >= 3:
                raise
            stop.wait(min(settle * 2 ** min(failures - 1, 3), 5))
            continue
        except (OSError, sqlite3.OperationalError) as exc:
            failures += 1
            prior = None
            if once and failures >= 3:
                raise
            if notify:
                notify(f"Update deferred ({type(exc).__name__}). Retrying.")
        finally:
            if events:
                events.close()
        delay = min(interval * 2 ** min(failures, 4), 60) if failures else interval
        stop.wait(min(delay, settle) if failures and once else delay)
