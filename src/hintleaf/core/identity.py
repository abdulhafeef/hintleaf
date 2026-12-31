"""Optional, read-only SHA-256 comparison of same-size files."""

import hashlib
import os
import stat
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event
from typing import BinaryIO

from .models import FileInfo, ScanError

CHUNK_SIZE = 1024 * 1024


def _check(file: FileInfo, current: os.stat_result) -> None:
    if not stat.S_ISREG(current.st_mode) or not file.matches(current):
        raise OSError("File changed since scanning")


@contextmanager
def checked_reader(file: FileInfo) -> Iterator[BinaryIO]:
    """Check the opened object as well as the path around every protected read."""
    _check(file, file.path.lstat())
    with file.path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        expected = file
        # CPython on Windows can report creation time as path ctime and
        # change time as handle ctime. Bind both reads to the same handle
        # change time only after matching the original creation time.
        if sys.platform == "win32" and file.ctime_ns == opened.st_birthtime_ns:
            expected = replace(file, ctime_ns=opened.st_ctime_ns)
        _check(expected, opened)
        yield stream
        _check(expected, os.fstat(stream.fileno()))
    _check(file, file.path.lstat())


def fingerprint(file: FileInfo, cancel: Event | None = None) -> str | None:
    """Return a hex digest, or None if cancelled. Raise OSError on stale data."""
    digest = hashlib.sha256()
    with checked_reader(file) as stream:
        while True:
            if cancel is not None and cancel.is_set():
                return None
            chunk = stream.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(slots=True)
class DuplicateReport:
    # Each group contains one representative path per independent file.
    groups: dict[str, list[Path]] = field(default_factory=dict)
    aliases: dict[Path, list[Path]] = field(default_factory=dict)
    errors: list[ScanError] = field(default_factory=list)
    hashed: int = 0
    cancelled: bool = False


def _verified(
    files: list[FileInfo], report: DuplicateReport, stop: Event
) -> list[FileInfo]:
    valid = []
    for file in files:
        if stop.is_set():
            break
        try:
            _check(file, file.path.lstat())
        except OSError as exc:
            report.errors.append(ScanError(file.path, "verify", str(exc)))
        else:
            valid.append(file)
    return valid


def _compare_size(
    candidates: list[FileInfo], report: DuplicateReport, stop: Event
) -> None:
    locations: dict[tuple[int, int] | str, list[FileInfo]] = defaultdict(list)
    for file in candidates:
        if stop.is_set():
            return
        locations[file.identity or str(file.path)].append(file)

    matches: dict[str, list[FileInfo]] = defaultdict(list)
    for paths in locations.values():
        if stop.is_set():
            return
        if len(paths) > 1:
            paths = _verified(paths, report, stop)
            if not paths:
                continue
            if len(paths) > 1:
                report.aliases[paths[0].path] = [f.path for f in paths[1:]]
        if len(locations) == 1:
            continue
        representative = paths[0]
        try:
            digest = fingerprint(representative, stop)
        except OSError as exc:
            report.errors.append(ScanError(representative.path, "hash", str(exc)))
            continue
        if digest is None:
            return
        report.hashed += 1
        matches[digest].append(representative)

    # An earlier candidate could have changed while reading a later one.
    for digest, group in matches.items():
        if stop.is_set():
            return
        if len(group) >= 2:
            valid = _verified(group, report, stop)
            if len(valid) >= 2:
                report.groups[digest] = [file.path for file in valid]


def find_duplicates(
    files: Iterable[FileInfo], cancel: Event | None = None
) -> DuplicateReport:
    """Compare independent files only. Never publish partial groups on cancellation."""
    stop = cancel or Event()
    report = DuplicateReport()
    sizes: dict[int, list[FileInfo]] = defaultdict(list)
    for file in files:
        if stop.is_set():
            break
        sizes[file.size].append(file)

    for candidates in sizes.values():
        if stop.is_set():
            break
        if len(candidates) >= 2:
            _compare_size(candidates, report, stop)

    report.cancelled = stop.is_set()
    if report.cancelled:
        report.groups.clear()
        report.aliases.clear()
    return report
