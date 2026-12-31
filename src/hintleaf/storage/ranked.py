"""Structural retrieval. FTS narrows candidates, source evidence orders them."""

import heapq
import sqlite3
from collections import Counter, deque
from collections.abc import Iterable, Iterator
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from threading import Event

from ..core.models import FileInfo
from ..extraction import FORMATS
from ..extraction.structure import Block, blocks
from ..search import Hit, Results, normalize, query_terms, search, tokens, words
from .content import _reference, _require_fts, _verified_copy, context
from .database import database, location, require_current
from .sources import check_cancel, permitted, record


def _window(text: str, terms: tuple[str, ...]) -> tuple[bool, int, int, int] | None:
    """Find a phrase or tightest span covering all terms, including repeats."""
    # Common case: a passage begins with the query. Avoid creating a counter
    # and a deque per term for every short exact hit.
    stream = words(text)
    for i, expected in enumerate(terms):
        item = next(stream, None)
        if item is None:
            return None
        if item[0] != expected:
            break
        if i == 0:
            first = item[1]
    else:
        return False, 0, first, item[2]
    recent = deque(maxlen=len(terms))
    positions = {t: deque(maxlen=n) for t, n in Counter(terms).items()}
    best = None
    for i, (word, start, end) in enumerate(words(text)):
        recent.append((word, start))
        if word not in positions:
            continue
        if word == terms[-1] and tuple(w for w, _ in recent) == terms:
            return False, 0, recent[0][1], end
        positions[word].append((i, start))
        if all(len(q) == q.maxlen for q in positions.values()):
            first, left = min(q[0] for q in positions.values())
            candidate = (True, i - first + 1 - len(terms), left, end)
            if best is None or candidate < best:
                best = candidate
    return best


def _parts(
    db: sqlite3.Connection, doc: int, markdown: bool, scores: dict[int, float]
) -> Iterator[tuple[sqlite3.Row, Block, tuple[str, ...], float]]:
    # Nonmatching headings still define the context of a matching paragraph.
    rows = db.execute("SELECT * FROM passages WHERE document=? ORDER BY id", (doc,))
    stack = []
    for row in rows:
        if row["page"] or row["paragraph"]:
            parts = [Block(0, row["text"], row["level"])]
        else:
            parts = blocks(row["text"], markdown)
        for part in parts:
            if part.level is not None:
                while stack and stack[-1][0] >= part.level:
                    stack.pop()
                stack.append((part.level, (row["heading"] or part.text)[:512]))
            if row["id"] in scores:
                yield row, part, tuple(title for _, title in stack), scores[row["id"]]


def _evidence(
    db: sqlite3.Connection,
    doc: int,
    file: FileInfo,
    scores: dict[int, float],
    terms: tuple[str, ...],
    scope: str,
    stop: Event,
) -> Iterator[Hit]:
    markdown = file.extension.casefold() in (".md", ".markdown")
    for row, part, chain, bm25 in _parts(db, doc, markdown, scores):
        check_cancel(stop)
        heading = row["heading"] or (part.text if part.level is not None else "")
        for label, text in (("Heading", heading), ("Paragraph", part.text)):
            if not text or (
                label == "Paragraph"
                and (scope == "heading" or (part.level is not None and not row["page"]))
            ):
                continue
            span = _window(text, terms)
            if span is None:
                continue
            loose, gap, left, right = span
            if label == "Heading":
                if part.level == 0:
                    label = "Title"
                elif file.extension.casefold() == ".txt":
                    label = "Heuristic heading"
                elif row["page"]:
                    label = (
                        "Inferred PDF heading"
                        if row["section"] == "inferred"
                        else "PDF outline heading"
                    )
            # Exact titles/headings beat exact body text. Loose headings never
            # outrank a phrase, and tighter unordered spans beat dispersed ones.
            rank = (6 if loose else 2) + (label == "Paragraph")
            if not loose and label == "Title":
                rank = 1
            reason = label + (" · all terms" if loose else " · exact phrase")
            if loose:
                reason += f" · {gap} intervening tokens"
            line = part.line + text.count("\n", 0, left) if part.line else None
            if right - left > 768:
                # Avoid returning an entire document for two distant query words.
                fragments = {}
                for word, start, end in words(text[left:right]):
                    if word in terms and word not in fragments:
                        fragments[word] = text[left + start : left + end]
                        if len(fragments) == len(set(terms)):
                            break
                snippet = " … ".join(fragments.values())
            else:
                snippet = context(text, left, right)
            yield Hit(
                file,
                reason,
                rank,
                [(f"Line {line}" if line else _reference(row), snippet)],
                1,
                chain,
                line,
                proximity=gap,
                relevance=bm25,
                page=row["page"],
                paragraph=row["paragraph"],
                match_type=label.casefold(),
            )
            break


def _order(hit: Hit) -> tuple:
    return (
        hit.rank,
        hit.proximity,
        hit.relevance,
        len(hit.file.name),
        normalize(hit.file.name),
        str(hit.file.path),
    )


def _best(matches: Iterator[Hit], limit: int) -> Hit | None:
    count = 0

    def counted() -> Iterator[Hit]:
        nonlocal count
        for candidate in matches:
            count += 1
            yield candidate

    best = heapq.nsmallest(limit, counted(), key=_order)
    if not best:
        return None
    hit = best[0]
    hit.excerpts = list(dict.fromkeys(h.excerpts[0] for h in best))
    hit.matching_parts = count
    return hit


def _documents(
    db: sqlite3.Connection,
    terms: tuple[str, ...],
    scope: str,
    extensions: set[str],
    stop: Event,
    passages: int,
    result: Results,
) -> Iterator[Hit]:
    expression = " AND ".join(f'"{t}"' for t in dict.fromkeys(terms))
    rows = db.execute(
        """SELECT p.document,p.id,terms.rank FROM terms
        JOIN passages p ON p.id=terms.rowid WHERE terms MATCH ?
        ORDER BY p.document,p.id""",
        (expression,),
    )
    for doc, parts in groupby(rows, lambda row: row["document"]):
        scores = {r["id"]: r["rank"] for r in parts}
        copies = db.execute(
            """SELECT f.*,d.digest FROM files f JOIN documents d
            ON f.document=d.id WHERE f.document=? AND EXISTS
            (SELECT 1 FROM membership JOIN roots USING(root)
            WHERE membership.path=f.path AND content=1) ORDER BY f.path""",
            (doc,),
        )
        verified = set()
        evidence: dict[bool, Hit | None] = {}
        for row in copies:
            check_cancel(stop)
            file = record(row)
            if extensions and file.extension[1:].casefold() not in extensions:
                continue
            if not _verified_copy(db, file, row["digest"], verified, stop):
                result.unavailable += 1
                continue
            markdown = file.extension.casefold() in (".md", ".markdown")
            if markdown not in evidence:
                matches = _evidence(db, doc, file, scores, terms, scope, stop)
                evidence[markdown] = _best(matches, passages)
            if hit := evidence[markdown]:
                yield hit if hit.file is file else replace(hit, file=file)


def ranked_search(
    query: str,
    *,
    scope: str = "combined",
    limit: int = 20,
    passages: int = 1,
    extensions: Iterable[str] = (),
    cancel: Event | None = None,
) -> Results:
    if scope not in {"combined", "heading", "document", "filename", "path"}:
        raise ValueError("Unknown scope")
    if min(limit, passages) < 1:
        raise ValueError("Limits must be positive")
    terms = query_terms(query)
    stop = cancel or Event()
    check_cancel(stop)
    suffixes = {ext.lstrip(".").casefold() for ext in extensions}
    result = Results()
    literal = normalize(query.strip())
    phrase = " " + " ".join(terms) + " "
    with database(location()) as db:
        require_current(db)
        roots = [
            Path(r[0])
            for r in db.execute("SELECT root FROM roots ORDER BY length(root) DESC")
        ]
        enabled = db.execute("SELECT 1 FROM roots WHERE content=1").fetchone()
        if not roots:
            result.notes.append("No indexed folders. Run hintleaf index add FOLDER.")
        if scope in ("combined", "heading", "document"):
            if not enabled:
                result.notes.append(
                    "Enable text with hintleaf index add FOLDER --content."
                )
            elif suffixes and not any("." + s in FORMATS for s in suffixes):
                enabled = False
                result.notes.append("Unsupported document format. Try filename search.")
            else:
                _require_fts(db)
                if db.execute(
                    "SELECT 1 FROM passages WHERE status='image-only'"
                ).fetchone():
                    result.notes.append(
                        "The index includes image-only pages without searchable text."
                    )
        seen = set()

        def candidates() -> Iterator[Hit]:
            if scope in ("combined", "heading", "document") and enabled:
                for hit in _documents(
                    db, terms, scope, suffixes, stop, passages, result
                ):
                    if scope == "combined":
                        seen.add(hit.file.path)
                    if scope == "combined" and literal in (
                        normalize(hit.file.name),
                        normalize(hit.file.path.stem),
                    ):
                        hit = replace(
                            hit, reason="Exact filename or stem · " + hit.reason, rank=0
                        )
                    elif (
                        scope == "combined"
                        and hit.rank > 4
                        and phrase in " " + " ".join(tokens(hit.file.name)) + " "
                    ):
                        hit = replace(
                            hit,
                            rank=4,
                            reason="Exact phrase in filename · " + hit.reason,
                        )
                    result.total += 1
                    yield hit
            if scope in ("combined", "filename", "path"):
                where = " AND ".join("instr(folded,?)>0" for _ in terms[:4])
                rows = db.execute("SELECT * FROM files WHERE " + where, terms[:4])
                names = search(
                    (f for f in map(record, rows) if f.path not in seen),
                    query,
                    limit=limit,
                    extensions=suffixes,
                    cancel=stop,
                    filename_only=scope == "filename",
                    available=lambda f: permitted(db, f),
                )
                result.total += names.total
                result.unavailable += names.unavailable
                for hit in names.hits:
                    if scope == "combined":
                        hit.rank = (
                            0
                            if hit.rank < 2
                            else (4 if hit.rank == 2 else 8 + hit.rank)
                        )
                    yield hit

        result.hits = heapq.nsmallest(limit, candidates(), key=_order)
        check_cancel(stop)
        for hit in result.hits:
            hit.relative = next(
                (
                    str(hit.file.path.relative_to(r))
                    for r in roots
                    if hit.file.path.is_relative_to(r)
                ),
                None,
            )
    return result
