"""Per-location authorization and shared, versioned document text."""

import hashlib
import sqlite3
import sys
from collections import deque
from collections.abc import Iterable, Iterator
from itertools import groupby
from pathlib import Path
from threading import Event

from ..core.identity import checked_reader, fingerprint
from ..core.models import FileInfo
from ..extraction import FORMATS, extract
from ..extraction.models import Document, Limits
from ..search import Hit, Results, query_terms, tokens, words
from .database import database, has_fts, location
from .sources import available, check_cancel, permitted, record

_RECHECK_CONTENT = sys.platform == "win32"


def _require_fts(db: sqlite3.Connection) -> None:
    if not has_fts(db):
        raise ValueError("Content requires SQLite FTS5. Filename search is available.")


def _store(db: sqlite3.Connection, digest: str, version: str, doc: Document) -> int:
    cursor = db.execute(
        """INSERT INTO documents(digest,extractor,status,warning)
        VALUES(?,?,?,?)""",
        (digest, version, doc.status, doc.warning),
    )
    key = cursor.lastrowid
    assert key is not None
    for part in doc.passages:
        row = db.execute(
            """INSERT INTO passages
            (document,page,paragraph,section,status,text,level,heading)
            VALUES(?,?,?,?,?,?,?,?)""",
            (
                key,
                part.page,
                part.paragraph,
                part.section,
                part.status,
                part.text,
                part.level,
                part.heading,
            ),
        )
        if part.text:
            db.execute(
                "INSERT INTO terms(rowid,body) VALUES(?,?)",
                (row.lastrowid, " ".join(tokens(part.text))),
            )
    return key


def _document(
    db: sqlite3.Connection, file: FileInfo, kind: str, limits: Limits, stop: Event
) -> tuple[int | None, str | None]:
    if file.size > limits.size:
        return None, "Size limit exceeded"
    if not permitted(db, file, content=True):
        return None, "Source unavailable or changed"
    try:
        with checked_reader(file) as source:
            data = source.read(file.size + 1)
    except OSError:
        return None, "Read failed"
    if len(data) != file.size or not available(file):
        return None, "Changed while reading"
    digest = hashlib.sha256(data).hexdigest()
    version = {"text": "text-1", "pdf": "pdf-3", "docx": "docx-2"}[kind]
    cached = db.execute(
        "SELECT id FROM documents WHERE digest=? AND extractor=?", (digest, version)
    ).fetchone()
    if cached:
        return cached[0], None
    try:
        doc = extract(data, kind, limits, stop)
    except InterruptedError:
        raise
    except OSError:
        return None, "Document worker unavailable"
    check_cancel(stop)
    if not permitted(db, file, content=True):
        return None, "Source changed during extraction"
    if doc.status in ("error", "unavailable", "limit"):
        return None, doc.warning
    return _store(db, digest, version, doc), None


def index_documents(
    db: sqlite3.Connection,
    stop: Event,
    limits: Limits,
    root: Path | None,
    *,
    only: Path | None = None,
) -> None:
    _require_fts(db)
    # Tokens have already been case-folded. ASCII treats non-ASCII marks as
    # token characters, preserving Kannada vowel signs inside words.
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS terms USING
               fts5(body,tokenize="ascii tokenchars '+#'")""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS drop_terms AFTER DELETE ON passages
               BEGIN DELETE FROM terms WHERE rowid=OLD.id; END""")
    # Refresh eligible legacy containers once. Keep their old text on failure.
    name = str(root) if root else None
    # Windows path ctime can be creation time. Recheck the digest even
    # when size and mtime match, reusing extracted passages on a cache hit.
    sql = """SELECT * FROM files WHERE (? OR document IS NULL OR document IN
        (SELECT id FROM documents WHERE extractor IN ('pdf-1','pdf-2','docx-1')))
        AND EXISTS
        (SELECT 1 FROM membership JOIN roots USING(root)
         WHERE membership.path=files.path AND content=1 AND (? IS NULL OR root=?))"""
    if only is None:
        rows = db.execute(sql, (_RECHECK_CONTENT, name, name))
    else:
        rows = db.execute(
            sql + " AND files.path=?", (_RECHECK_CONTENT, name, name, str(only))
        )
    for row in rows:
        check_cancel(stop)
        file = record(row)
        kind = FORMATS.get(file.extension.casefold())
        if not kind:
            continue
        key, error = _document(db, file, kind, limits, stop)
        db.execute(
            "UPDATE files SET document=?,error=? WHERE path=?",
            (key or row["document"], error, row["path"]),
        )


def excerpt(text: str, terms: tuple[str, ...]) -> str:
    """Use original offsets and keep whitespace-delimited context intact."""
    recent = deque(maxlen=len(terms))
    for token, start, end in words(text):
        recent.append((token, start))
        if token != terms[-1] or tuple(t for t, _ in recent) != terms:
            continue
        first = recent[0][1]
        return context(text, first, end)
    return ""


def context(text: str, first: int, end: int) -> str:
    left = max(0, first - 85)
    right = min(len(text), end + 85)
    while left and left < first and not text[left - 1].isspace():
        left += 1
    while right < len(text) and right > end and not text[right].isspace():
        right -= 1
    return (
        ("…" if left else "")
        + text[left:right].strip()
        + ("…" if right < len(text) else "")
    )


def _matches(db: sqlite3.Connection, phrase: str) -> Iterator[sqlite3.Row]:
    # FTS supplies passage ids. Do not duplicate a large passage for every copy.
    yield from db.execute(
        """SELECT p.id,p.document,p.page,p.paragraph,p.section
        FROM terms JOIN passages p ON p.id=terms.rowid
        JOIN documents d ON d.id=p.document
        WHERE terms MATCH ? ORDER BY d.digest,d.extractor,p.id""",
        (phrase,),
    )


def _reference(row: sqlite3.Row) -> str:
    if row["page"]:
        return f"Page {row['page']}"
    if row["paragraph"]:
        style = row["section"]
        suffix = f" ({style})" if style else ""
        return f"Paragraph {row['paragraph']}{suffix}"
    return "Text"


def _verified_copy(
    db: sqlite3.Connection,
    file: FileInfo,
    digest: str,
    verified: set[tuple[tuple[int, int], int, int, int]],
    stop: Event,
) -> bool:
    """Reuse only this document's successful hash for the same physical snapshot."""
    if not permitted(db, file, content=True):
        return False
    key = (
        (file.identity, file.size, file.mtime_ns, file.ctime_ns)
        if file.identity
        else None
    )
    try:
        if key and key in verified:
            # A different hard link still needs its own access and descriptor checks.
            with checked_reader(file):
                pass
        elif fingerprint(file, stop) != digest:
            return False
    except OSError:
        return False
    if not available(file):
        return False
    if key:
        verified.add(key)
    return True


def content_search(
    query: str,
    *,
    limit: int = 20,
    extensions: Iterable[str] = (),
    cancel: Event | None = None,
    passages: int = 1,
) -> Results:
    if limit < 1 or passages < 1:
        raise ValueError("Limits must be positive")
    terms = query_terms(query)
    phrase = '"' + " ".join(terms) + '"'
    suffixes = {ext.lstrip(".").casefold() for ext in extensions}
    stop = cancel or Event()
    check_cancel(stop)
    result = Results()
    with database(location()) as db:
        _require_fts(db)
        if not db.execute("SELECT 1 FROM roots WHERE content=1").fetchone():
            raise ValueError("Enable content using hintleaf index add FOLDER --content")

        for key, parts in groupby(_matches(db, phrase), lambda r: r["document"]):
            selected = []
            count = 0
            for part in parts:
                check_cancel(stop)
                count += 1
                if count <= passages:
                    selected.append(part)
            rows = db.execute(
                """SELECT files.*,digest FROM files JOIN documents
                ON files.document=documents.id WHERE document=? AND EXISTS
                (SELECT 1 FROM membership JOIN roots USING(root)
                 WHERE membership.path=files.path AND content=1) ORDER BY path""",
                (key,),
            )
            verified = set()
            snippets = []
            for row in rows:
                check_cancel(stop)
                file = record(row)
                if suffixes and file.extension[1:].casefold() not in suffixes:
                    continue
                valid = _verified_copy(db, file, row["digest"], verified, stop)
                check_cancel(stop)
                if not valid:
                    result.unavailable += 1
                    continue
                result.total += 1
                if len(result.hits) >= limit:
                    continue
                if not snippets:
                    for part in selected:
                        text = db.execute(
                            "SELECT text FROM passages WHERE id=?", (part["id"],)
                        ).fetchone()[0]
                        snippets.append((_reference(part), excerpt(text, terms)))
                result.hits.append(
                    Hit(
                        file,
                        "Document phrase",
                        0,
                        snippets,
                        count,
                        page=selected[0]["page"],
                        paragraph=selected[0]["paragraph"],
                        match_type="phrase",
                    )
                )
    return result
