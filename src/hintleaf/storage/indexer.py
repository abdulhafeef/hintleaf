"""Transactional manual reconciliation. No background filesystem access."""

import os
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from threading import Event
from time import time_ns

from ..core.models import FileInfo
from ..core.scanner import scan
from ..extraction.models import DEFAULT_LIMITS, Limits
from ..search import Results, normalize, query_terms, search
from . import history
from .content import index_documents
from .database import database, location
from .sources import check_cancel, identity, permitted, record


def indexed_search(
    query: str,
    *,
    limit: int = 20,
    extensions: Iterable[str] = (),
    cancel: Event | None = None,
) -> Results:
    with database(location()) as db:
        # Necessary substring condition only. The shared ranker decides the match.
        terms = query_terms(query)[:4]
        condition = " AND ".join("instr(folded,?)>0" for _ in terms)
        rows = db.execute("SELECT * FROM files WHERE " + condition, terms)
        return search(
            map(record, rows),
            query,
            limit=limit,
            extensions=extensions,
            cancel=cancel,
            available=lambda f: permitted(db, f),
        )


def _prune(db: sqlite3.Connection) -> None:
    db.execute("""DELETE FROM files WHERE NOT EXISTS
        (SELECT 1 FROM membership WHERE membership.path=files.path)""")
    db.execute("""UPDATE files SET document=NULL,error=NULL
        WHERE (document IS NOT NULL OR error IS NOT NULL) AND NOT EXISTS
        (SELECT 1 FROM membership JOIN roots USING(root)
        WHERE membership.path=files.path AND roots.content=1)""")
    db.execute("""DELETE FROM documents WHERE NOT EXISTS
        (SELECT 1 FROM files WHERE files.document=documents.id)""")


def remove(root: Path | None) -> None:
    with database(location(), write=True) as db:
        if root is None:
            db.execute("DELETE FROM roots")
        else:
            count = db.execute(
                "DELETE FROM roots WHERE root=?",
                (os.path.abspath(root),),
            ).rowcount
            if not count:
                raise ValueError("Folder is not registered")
        _prune(db)


def _nested_storage(
    db: sqlite3.Connection, root: Path, stop: Event
) -> set[tuple[Path, int]]:
    """Remember directories previously backed by a different filesystem.

    Use the previous snapshot even for rebuilds. A mount point may still
    exist as an ordinary, readable directory after a disk is disconnected.
    """
    device = root.lstat().st_dev
    rows = db.execute(
        """SELECT f.path,f.identity FROM membership m
        JOIN files f USING(path) WHERE m.root=? AND f.identity NOT LIKE ?""",
        (str(root), f"{device}:%"),
    )
    parents = set()
    for row in rows:
        check_cancel(stop)
        parents.add((Path(row["path"]).parent, int(row["identity"].split(":")[0])))
    return parents


def _check_storage(parents: set[tuple[Path, int]], stop: Event) -> None:
    for path, device in parents:
        check_cancel(stop)
        # A subfolder may have been deleted normally. Its nearest surviving
        # ancestor must still be on the expected device.
        parent = path
        while True:
            try:
                info = parent.lstat()
                break
            except FileNotFoundError:
                if parent == parent.parent:
                    raise
                parent = parent.parent
        if info.st_dev != device or parent.resolve(strict=True) != parent:
            raise OSError(
                f"Storage unavailable or redirected under {path}. "
                "Reconnect it or remove the registered root explicitly."
            )


TEMPORARY = ("*.tmp", "*.part", "*.crdownload", "*.download", "~$*", "*~")


def _refresh_root(
    db: sqlite3.Connection, root: Path, content: bool, stop: Event
) -> None:
    key = identity(root.lstat())
    name = str(root)
    previous = db.execute(
        "SELECT identity,updated FROM roots WHERE root=?", (name,)
    ).fetchone()
    if root.resolve(strict=True) != root or (previous and previous[0] != key):
        raise OSError(f"Root changed or redirected: {root}. Check the mount.")
    result = scan([root], exclude=TEMPORARY, include_hidden=False, cancel=stop)
    check_cancel(stop)
    if result.errors or not result.directories:
        reason = result.errors[0].message if result.errors else "Hidden or linked root"
        raise OSError(f"Incomplete scan of {root}: {reason}. Index unchanged.")
    db.execute(
        """INSERT INTO roots VALUES(?,?,?,?)
        ON CONFLICT(root) DO UPDATE SET updated=excluded.updated,
        content=excluded.content""",
        (name, key, content, time_ns()),
    )
    old = {
        row[0]
        for row in db.execute("SELECT path FROM membership WHERE root=?", (name,))
    }
    index = location().resolve()
    index_key = identity(index.stat())
    for file in result.files:
        check_cancel(stop)
        path = str(file.path)
        file_key = f"{file.identity[0]}:{file.identity[1]}" if file.identity else None
        if (
            file.path == index
            or path.startswith(str(index) + "-")
            or (index_key and index_key == file_key)
        ):
            continue
        db.execute(
            """INSERT INTO files(path,folded,size,mtime,ctime,identity)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(path) DO UPDATE SET size=excluded.size,mtime=excluded.mtime,
                ctime=excluded.ctime,identity=excluded.identity,document=NULL,error=NULL
            WHERE (size,mtime,ctime,identity) IS NOT
                (excluded.size,excluded.mtime,excluded.ctime,excluded.identity)""",
            (path, normalize(path), file.size, file.mtime_ns, file.ctime_ns, file_key),
        )
        if path in old:
            old.remove(path)
        else:
            db.execute("INSERT INTO membership VALUES(?,?)", (name, path))
    if identity(root.lstat()) != key:
        raise OSError("Root changed during indexing")
    if previous and old:
        history.remember(db, name, old, previous["updated"])
    db.executemany(
        "DELETE FROM membership WHERE root=? AND path=?", ((name, p) for p in old)
    )


def refresh(
    root: Path | None = None,
    *,
    rebuild: bool = False,
    cancel: Event | None = None,
    content: bool = False,
    limits: Limits = DEFAULT_LIMITS,
    expected: dict[str, FileInfo] | None = None,
) -> None:
    if rebuild and root is not None:
        raise ValueError("Rebuild operates on all registered folders")
    stop = cancel or Event()
    check_cancel(stop)
    if root is not None:
        if root.is_symlink() or root.is_junction():
            raise ValueError("Select the real folder instead of a link")
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise NotADirectoryError("Select a directory")
    with database(location(), create=root is not None, write=True) as db:
        if root is not None:
            selected = {root: content}
        else:
            selected = {
                Path(row["root"]): bool(row["content"])
                for row in db.execute("SELECT * FROM roots")
            }
        volumes = set()
        for folder in selected:
            volumes.update(_nested_storage(db, folder, stop))
        _check_storage(volumes, stop)
        if rebuild:
            db.execute("UPDATE files SET document=NULL,error=NULL")
            db.execute("DELETE FROM documents")
        for folder, enabled in selected.items():
            check_cancel(stop)
            _refresh_root(db, folder, enabled, stop)
        if expected is not None:
            rows = db.execute("""SELECT * FROM files WHERE EXISTS
                (SELECT 1 FROM membership WHERE membership.path=files.path)""")
            if {str(f.path): f for f in map(record, rows)} != expected:
                raise BlockingIOError("Sources changed since polling")
        if any(selected.values()):
            index_documents(db, stop, limits, root)
        _prune(db)
        history.reconcile(db)
        if expected is not None:
            for file in expected.values():
                check_cancel(stop)
                if not file.matches(file.path.lstat()):
                    raise BlockingIOError("Source changed while synchronizing")
        _check_storage(volumes, stop)
        check_cancel(stop)


def edit_sample(db: sqlite3.Connection, path: Path) -> FileInfo | None:
    """Only an extant, unaliased file in a registered root can take the shortcut."""
    row = db.execute("SELECT identity FROM files WHERE path=?", (str(path),)).fetchone()
    if not row or not row["identity"]:
        return None
    info = path.lstat()
    if info.st_nlink != 1 or identity(info) != row["identity"]:
        return None
    file = FileInfo.from_stat(path, info)
    return file if permitted(db, file) else None


def refresh_edit(sample: FileInfo, stop: Event) -> None:
    """Reconcile one in-place write without changing root membership or history."""
    path = sample.path
    with database(location(), write=True) as db:
        check_cancel(stop)
        if edit_sample(db, path) != sample:
            raise BlockingIOError("Edit did not stabilize")
        old = db.execute(
            "SELECT document FROM files WHERE path=?", (str(path),)
        ).fetchone()[0]
        db.execute(
            """UPDATE files SET size=?,mtime=?,ctime=?,document=NULL,error=NULL
                   WHERE path=?""",
            (sample.size, sample.mtime_ns, sample.ctime_ns, str(path)),
        )
        if permitted(db, sample, content=True):
            index_documents(db, stop, DEFAULT_LIMITS, None, only=path)
        if old is not None:
            db.execute(
                """DELETE FROM documents WHERE id=? AND NOT EXISTS
                         (SELECT 1 FROM files WHERE document=?)""",
                (old, old),
            )
        if edit_sample(db, path) != sample:
            raise BlockingIOError("Edit changed during indexing")
        check_cancel(stop)
