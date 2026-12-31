"""Convert SQLite records and validate current source paths."""

import os
import sqlite3
import stat
from pathlib import Path
from threading import Event

from ..core.models import FileInfo
from ..core.scanner import trash_path


def identity(info: os.stat_result) -> str | None:
    return f"{info.st_dev}:{info.st_ino}" if info.st_ino else None


def record(row: sqlite3.Row) -> FileInfo:
    key = row["identity"]
    pair = None
    if key:
        dev, ino = key.split(":")
        pair = (int(dev), int(ino))
    return FileInfo(Path(row["path"]), row["size"], row["mtime"], row["ctime"], pair)


def available(file: FileInfo) -> bool:
    """Reject redirected, missing or replaced paths before displaying a result."""
    try:
        info = os.lstat(file.path)
        return (
            stat.S_ISREG(info.st_mode)
            and file.matches(info)
            and (
                os.path.realpath(file.path, strict=True) == str(file.path)
                if os.name == "posix"
                else file.path.resolve(strict=True) == file.path
            )
            and os.access(file.path, os.R_OK)
        )
    except (OSError, RuntimeError):
        return False


def check_cancel(stop: Event) -> None:
    if stop.is_set():
        raise InterruptedError("Cancelled. Previous index preserved.")


def permitted(db: sqlite3.Connection, file: FileInfo, *, content: bool = False) -> bool:
    """Check current membership and the registered root's filesystem identity."""
    if trash_path(file.path) or not available(file):
        return False
    for row in db.execute(
        """SELECT root,identity FROM membership JOIN roots USING(root)
        WHERE path=? AND content>=?""",
        (str(file.path), content),
    ):
        root = row["root"]
        # On POSIX both paths are absolute and canonical. Include the separator
        # so that e.g. /notes-old never inherits access from /notes.
        inside = (
            str(file.path).startswith(root.rstrip("/") + "/")
            if os.name == "posix"
            else file.path.is_relative_to(Path(root))
        )
        try:
            if inside and identity(os.lstat(root)) == row["identity"]:
                return True
        except OSError:
            continue
    return False
