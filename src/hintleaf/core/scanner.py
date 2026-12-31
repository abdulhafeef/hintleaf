"""Iterative traversal of explicitly supplied roots."""

import os
import stat
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path
from threading import Event

from .models import FileInfo, ScanError, ScanResult


def _hidden(path: Path, info: os.stat_result) -> bool:
    return path.name.startswith(".") or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN
    )


def _link(info: os.stat_result) -> bool:
    # Windows junctions and other reparse points can redirect traversal too.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def scan(
    roots: Iterable[str | Path],
    *,
    include_hidden: bool = False,
    exclude: Iterable[str] = (),
    extensions: Iterable[str] = (),
    cancel: Event | None = None,
) -> ScanResult:
    """Collect regular file metadata without opening file contents."""
    result = ScanResult()
    stop = cancel or Event()
    patterns = tuple(exclude)
    suffixes = {"." + ext.lstrip(".").casefold() for ext in extensions}
    pending = []
    for root in roots:
        if root == "":
            raise ValueError("Directory cannot be empty")
        pending.append(Path(root).absolute())
    seen: set[tuple[int, int] | str] = set()

    def excluded(path: Path, info: os.stat_result) -> bool:
        return (not include_hidden and _hidden(path, info)) or any(
            fnmatchcase(path.name, pattern) for pattern in patterns
        )

    def inspect_file_or_directory(path: Path) -> None:
        try:
            # On Windows DirEntry.stat may omit device/inode information.
            metadata = path.lstat()
        except OSError as exc:
            result.errors.append(ScanError(path, "inspect", str(exc)))
            result.skipped_files += 1
            return
        if _link(metadata):
            result.skipped_links += 1
        elif stat.S_ISDIR(metadata.st_mode):
            pending.append(path)
        elif (
            not stat.S_ISREG(metadata.st_mode)
            or excluded(path, metadata)
            or (suffixes and path.suffix.casefold() not in suffixes)
        ):
            result.skipped_files += 1
        else:
            result.files.append(FileInfo.from_stat(path, metadata))

    while pending and not stop.is_set():
        directory = pending.pop()
        try:
            info = directory.lstat()
            if _link(info):
                result.skipped_links += 1
                continue
            if ".." in directory.parts:
                directory = directory.resolve(strict=True)
            if not stat.S_ISDIR(info.st_mode):
                raise NotADirectoryError("Expected a directory")
            if excluded(directory, info):
                result.skipped_directories += 1
                continue
            key = (
                (info.st_dev, info.st_ino) if info.st_ino else str(directory.resolve())
            )
            if key in seen:
                result.repeated_directories += 1
                continue

            with os.scandir(directory) as entries:
                seen.add(key)
                result.directories += 1
                for entry in entries:
                    if stop.is_set():
                        break
                    path = Path(entry.path)
                    inspect_file_or_directory(path)
        except OSError as exc:
            result.errors.append(ScanError(directory, "scan", str(exc)))
            result.skipped_directories += 1

    result.cancelled = stop.is_set()
    return result
