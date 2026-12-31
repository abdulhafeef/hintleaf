"""Foreground metadata polling with one coalesced invalidation and no daemon."""

import math
import sqlite3
from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic

from .core.models import FileInfo
from .core.scanner import scan
from .storage.database import database, location
from .storage.indexer import TEMPORARY, refresh
from .storage.sources import check_cancel, identity


def snapshot(stop: Event) -> dict[str, FileInfo]:
    """A hint only. Refresh re-reads current registrations under the write lock."""
    index = location().resolve()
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
    result = scan(roots, exclude=TEMPORARY, cancel=stop)
    check_cancel(stop)
    if result.errors or not result.directories:
        raise OSError("Incomplete poll. Check storage and permissions.")
    return {
        str(f.path): f
        for f in result.files
        if f.path != index and not str(f.path).startswith(str(index) + "-")
    }


def watch(
    stop: Event,
    *,
    interval: float = 5,
    settle: float = 0.5,
    period: float = 300,
    notify: Callable[[str], None] | None = None,
    once: bool = False,
) -> None:
    """A single polling loop applies backpressure during slow refreshes.

    A burst, overflow or missed change always costs at most one pending refresh.
    Two matching samples are required before publishing a new snapshot.
    """
    if any(not math.isfinite(v) or v <= 0 for v in (interval, settle, period)):
        raise ValueError("Polling times must be finite and positive")
    prior = None
    due = 0.0
    failures = 0
    while not stop.is_set():
        try:
            current = snapshot(stop)
            if current != prior or monotonic() >= due:
                if stop.wait(settle):
                    return
                if current != snapshot(stop):
                    raise BlockingIOError("Files still changing")
                refresh(cancel=stop, expected=current)
                prior = current
                due = monotonic() + period
                if notify:
                    notify(f"Synchronized {len(current)} files.")
                if once:
                    return
            failures = 0
        except InterruptedError:
            if not stop.is_set():
                raise
            return
        except (OSError, sqlite3.OperationalError) as exc:
            failures += 1
            if once and failures >= 3:
                raise
            if notify:
                notify(f"Update deferred ({type(exc).__name__}). Retrying.")
        stop.wait(min(interval * 2 ** min(failures, 4), 60) if failures else interval)
