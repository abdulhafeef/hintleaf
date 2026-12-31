"""Storage location, schema and atomic connection lifetime."""

import os
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
BEGIN IMMEDIATE;
PRAGMA application_id=1212961862;
PRAGMA user_version=1;
CREATE TABLE roots (
    root TEXT PRIMARY KEY NOT NULL,
    identity TEXT,
    content INTEGER NOT NULL CHECK(content IN (0,1)),
    updated INTEGER NOT NULL
);
CREATE TABLE documents (
    id INTEGER PRIMARY KEY,
    digest TEXT NOT NULL,
    extractor TEXT NOT NULL,
    status TEXT NOT NULL,
    warning TEXT,
    UNIQUE(digest, extractor)
);
CREATE TABLE files (
    path TEXT PRIMARY KEY NOT NULL,
    folded TEXT NOT NULL,
    size INTEGER NOT NULL CHECK(size>=0),
    mtime INTEGER NOT NULL,
    ctime INTEGER NOT NULL,
    identity TEXT,
    document INTEGER REFERENCES documents(id),
    error TEXT
);
CREATE INDEX by_document ON files(document);
CREATE INDEX by_identity ON files(identity);
CREATE TABLE membership (
    root TEXT REFERENCES roots(root) ON DELETE CASCADE,
    path TEXT REFERENCES files(path) ON DELETE CASCADE,
    PRIMARY KEY(root,path)
) WITHOUT ROWID;
CREATE INDEX by_path ON membership(path);
CREATE TABLE passages (
    id INTEGER PRIMARY KEY,
    document INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page INTEGER,
    paragraph INTEGER,
    section TEXT,
    status TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX by_source ON passages(document);
COMMIT;
"""


def location() -> Path:
    if override := os.getenv("HINTLEAF_INDEX"):
        return Path(override).expanduser().absolute()
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path(os.getenv("XDG_DATA_HOME", ""))
        if not base.is_absolute():
            base = Path.home() / ".local/share"
    return base / "hintleaf/index.sqlite3"


def migrate(db: sqlite3.Connection) -> None:
    """Run inside the caller's write transaction. Never use executescript here."""
    db.execute("ALTER TABLE passages ADD COLUMN level INTEGER")
    db.execute("ALTER TABLE passages ADD COLUMN heading TEXT")
    db.execute("""CREATE TABLE tracking (
        root TEXT PRIMARY KEY REFERENCES roots(root) ON DELETE CASCADE
    ) WITHOUT ROWID""")
    db.execute("""CREATE TABLE history (
        root TEXT REFERENCES tracking(root) ON DELETE CASCADE,
        path TEXT NOT NULL, identity TEXT, size INTEGER NOT NULL,
        mtime INTEGER NOT NULL, seen INTEGER NOT NULL,
        PRIMARY KEY(root,path)
    ) WITHOUT ROWID""")
    db.execute("PRAGMA user_version=2")


def require_current(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] == 1:
        raise ValueError("Run hintleaf index refresh to upgrade this v0.2 index.")


@contextmanager
def database(
    path: Path, *, create: bool = False, write: bool = False
) -> Iterator[sqlite3.Connection]:
    """One snapshot per operation. Only initialize a file we created exclusively."""
    new = False
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = Path(str(path) + suffix)
        if sidecar.is_symlink() or (
            sidecar.exists()
            and (
                not path.exists()
                or not sidecar.is_file()
                or sidecar.stat().st_nlink != 1
            )
        ):
            raise ValueError("Unsafe SQLite sidecars. Select a fresh index location.")
    if create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
            new = True
    if not path.exists():
        raise FileNotFoundError("No index. Run hintleaf index add FOLDER first.")
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Use a dedicated regular file for the index")
    if os.name == "posix":
        info = path.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise PermissionError("Index requires private ownership and mode 0600")
    mode = "rw" if create or write else "ro"
    db = sqlite3.connect(
        f"{path.absolute().as_uri()}?mode={mode}",
        uri=True,
        timeout=1,
        isolation_level=None,
    )
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        if new:
            db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE" if mode == "rw" else "BEGIN")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        app_id = db.execute("PRAGMA application_id").fetchone()[0]
        if app_id != 1212961862 or version not in (1, 2):
            raise ValueError(
                "Unknown or damaged index. Preserve it and choose a new HINTLEAF_INDEX."
            )
        if version == 1 and mode == "rw":
            migrate(db)
        yield db
        db.commit()
    finally:
        db.close()  # SQLite rolls back any unfinished transaction.


def has_fts(db: sqlite3.Connection) -> bool:
    return bool(
        db.execute("SELECT 1 FROM pragma_module_list WHERE name='fts5'").fetchone()
    )
