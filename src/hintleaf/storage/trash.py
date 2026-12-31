"""Read only targeted FreeDesktop metadata. Never enumerate Trash or read payloads."""

import os
import re
import sqlite3
import stat
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from time import time
from urllib.parse import unquote

from ..core.scanner import trash_home
from .sources import identity


def supported() -> bool:
    return sys.platform.startswith("linux")


def parse(data: bytes, base: Path) -> tuple[Path, str]:
    lines = data.decode("utf-8").splitlines()
    if not lines or lines[0] != "[Trash Info]":
        raise ValueError("Bad header")
    fields = {}
    for line in lines[1:]:
        key, sep, value = line.partition("=")
        if sep:
            if key in ("Path", "DeletionDate") and key in fields:
                raise ValueError("Ambiguous Trash metadata")
            fields[key] = value
    date = fields.get("DeletionDate", "")
    raw = fields.get("Path", "")
    if not raw or re.search(r"%(?![0-9A-Fa-f]{2})", raw):
        raise ValueError("Invalid path")
    decoded = unquote(raw, errors="strict")
    original = Path(decoded)
    if (
        ".." in original.parts
        or "\x00" in decoded
        or original.drive
        or original.as_posix() != decoded
    ):
        raise ValueError("Unsafe original path")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", date):
        raise ValueError("Invalid date")
    datetime.fromisoformat(date)
    return base / original, date


def _locations(parent: Path) -> Iterator[tuple[Path, Path]]:
    home = trash_home()
    yield home, home.parent
    top = parent
    while top != top.parent and not top.is_mount():
        top = top.parent
    uid = os.getuid()
    yield top / f".Trash-{uid}", top
    shared = top / ".Trash"
    if (
        shared.is_dir()
        and not shared.is_symlink()
        and shared.stat().st_mode & stat.S_ISVTX
    ):
        yield shared / str(uid), top


def _probe(folder: Path, base: Path, row: sqlite3.Row) -> str | None:
    path = Path(row["path"])
    for directory in (folder, folder / "files", folder / "info"):
        info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or directory.resolve(strict=True) != directory
            or info.st_uid != os.getuid()
            or info.st_mode & 0o022
        ):
            return None
    item = folder / "files" / path.name
    info = item.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink != 1
        or identity(info) != row["identity"]
        or (info.st_size, info.st_mtime_ns) != (row["size"], row["mtime"])
    ):
        return None
    meta = folder / "info" / (path.name + ".trashinfo")
    with os.fdopen(
        os.open(meta, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        detail = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(detail.st_mode)
            or detail.st_uid != os.getuid()
            or detail.st_nlink != 1
            or detail.st_size > 8192
        ):
            return None
        original, date = parse(f.read(8193), base)
        if (
            meta.lstat().st_ino != detail.st_ino
            or meta.lstat().st_mtime_ns != detail.st_mtime_ns
        ):
            return None
    local = datetime.fromisoformat(date)
    stamp = local.timestamp()
    if (
        local.replace(fold=1).timestamp() != stamp
        or datetime.fromtimestamp(stamp) != local
    ):
        return None  # Local wall clock is ambiguous or nonexistent.

    if (
        original == path
        and row["seen"] // 1_000_000_000 <= stamp <= time()
        and item.lstat() == info
    ):
        return date
    return None


def find(row: sqlite3.Row) -> str | None:
    if supported() and row["identity"]:
        try:
            for folder, base in _locations(Path(row["path"]).parent):
                try:
                    if date := _probe(folder, base, row):
                        return date
                except (OSError, ValueError, OverflowError, RuntimeError):
                    continue
        except OSError:
            return None
    return None
