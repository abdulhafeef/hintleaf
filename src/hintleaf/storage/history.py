"""Optional path history. Never copy content, fingerprints or excerpts here."""

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .database import database, location, require_current
from .sources import available, identity, record


@dataclass(frozen=True)
class Entry:
    path: Path
    state: str
    explanation: str
    deletion_date: str | None = None


def configure(action: str, root: Path | None = None) -> None:
    with database(location(), write=True) as db:
        if action == "clear":
            db.execute("DELETE FROM history")
        elif action in ("enable", "disable") and root is not None:
            name = os.path.abspath(root)
            if not db.execute("SELECT 1 FROM roots WHERE root=?", (name,)).fetchone():
                raise ValueError("Use an absolute registered path from index list")
            if action == "enable":
                db.execute("INSERT OR IGNORE INTO tracking VALUES(?)", (name,))
            else:
                db.execute("DELETE FROM tracking WHERE root=?", (name,))
        else:
            raise ValueError(
                "Select enable or disable with a registered folder, or clear"
            )


def remember(db: sqlite3.Connection, name: str, old: set[str], seen: int) -> None:
    if not db.execute("SELECT 1 FROM tracking WHERE root=?", (name,)).fetchone():
        return
    db.executemany(
        """INSERT OR REPLACE INTO history
        SELECT ?,path,identity,size,mtime,? FROM files WHERE path=?""",
        ((name, seen, path) for path in old),
    )


def reconcile(db: sqlite3.Connection) -> None:
    # A live identical snapshot at another authorized location could be a move
    # or an alias. Suppress ambiguous history rather than claim a deletion.
    db.execute("""DELETE FROM history WHERE EXISTS (
        SELECT 1 FROM files f WHERE f.path=history.path)
        OR EXISTS (SELECT 1 FROM files f WHERE f.identity=history.identity
        AND f.size=history.size AND f.mtime=history.mtime)""")


def _state(row: sqlite3.Row) -> Entry | None:
    path = Path(row["path"])
    root = Path(row["root"])
    try:
        if (
            not path.is_relative_to(root)
            or root.resolve(strict=True) != root
            or identity(root.lstat()) != row["root_id"]
        ):
            return Entry(path, "storage unavailable", "Check the registered folder.")
        if path.parent.resolve(strict=True) != path.parent:
            return Entry(path, "unknown", "Parent redirected.")
        parent = path.parent.stat()
        if row["identity"] and str(parent.st_dev) != row["identity"].split(":")[0]:
            return Entry(path, "storage unavailable", "Check the volume.")
        if not os.access(path.parent, os.R_OK | os.X_OK):
            raise PermissionError
        try:
            path.lstat()
        except FileNotFoundError:
            return Entry(
                path, "missing", "Absent from its accessible parent. It may have moved."
            )
        if not os.access(path, os.R_OK):
            raise PermissionError
        if "ctime" in tuple(row.keys()) and not available(record(row)):
            return Entry(
                path, "unknown", "Source changed or redirected. Refresh the index."
            )
        return None
    except PermissionError:
        return Entry(path, "permission denied", "Check folder and file permissions.")
    except FileNotFoundError:
        return Entry(path, "storage unavailable", "Root or parent unavailable.")
    except (RuntimeError, OSError):
        return Entry(path, "unknown", "Could not verify the source.")


def entries(*, trash: bool = False, limit: int = 100) -> list[Entry]:
    from .trash import find, supported

    if limit < 1:
        raise ValueError("Limit must be positive")
    if trash and not supported():
        raise ValueError("Trash matching is supported only on Linux")
    results = []
    seen = set()
    with database(location()) as db:
        require_current(db)
        for table in ("history", "membership JOIN files USING(path)"):
            if trash and table != "history":
                continue
            rows = db.execute(f"""SELECT t.*,roots.identity AS root_id FROM
                (SELECT * FROM {table}) t JOIN roots USING(root) ORDER BY path""")
            for row in rows:
                path = Path(row["path"])
                if path in seen:
                    continue
                entry = _state(row)
                if not entry:
                    continue
                if trash:
                    if entry.state != "missing" or not (date := find(row)):
                        continue
                    current = _state(row)
                    if not current or current.state != "missing":
                        continue
                    entry = Entry(
                        path, "in Trash", "Use your file manager’s Trash view.", date
                    )
                results.append(entry)
                seen.add(path)
                if len(results) >= limit:
                    return results
    return results
