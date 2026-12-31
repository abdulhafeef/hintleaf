"""Literal Unicode search over metadata, independent of the filesystem."""

import heapq
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from threading import Event

from .core.models import FileInfo


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text.casefold())


def words(text: str) -> Iterator[tuple[str, int, int]]:
    """Yield normalized tokens with offsets in the original string."""
    start = 0
    for i, char in enumerate(text):
        if (
            char.isalnum()
            or char in "+#\u200c\u200d"
            or unicodedata.category(char).startswith("M")
        ):
            continue
        if start < i:
            yield normalize(text[start:i]), start, i
        start = i + 1
    if start < len(text):
        yield normalize(text[start:]), start, len(text)


def tokens(text: str) -> tuple[str, ...]:
    return tuple(word for word, _, _ in words(text))


def query_terms(query: str) -> tuple[str, ...]:
    terms = tokens(query)
    if not terms or len(query) > 512 or len(terms) > 64:
        raise ValueError("Enter 1–64 search terms (up to 512 characters)")
    return terms


@dataclass(slots=True)
class Hit:
    file: FileInfo
    reason: str
    rank: int
    excerpts: list[tuple[str, str]] = field(default_factory=list)
    matching_parts: int = 0
    hierarchy: tuple[str, ...] = ()
    line: int | None = None
    relative: str | None = None
    availability: str = "available"
    proximity: int = 0
    relevance: float = 0.0
    page: int | None = None
    paragraph: int | None = None
    match_type: str = "metadata"


@dataclass(slots=True)
class Results:
    hits: list[Hit] = field(default_factory=list)
    total: int = 0
    unavailable: int = 0
    cancelled: bool = False
    notes: list[str] = field(default_factory=list)


def _quality(term: str, candidates: tuple[str, ...]) -> int:
    if term in candidates:
        return 3
    if len(term) <= 2 or term.isdecimal() or "+" in term or "#" in term:
        return 0
    if any(token.startswith(term) for token in candidates):
        return 2
    return int(any(term in token for token in candidates))


def _rank(
    file: FileInfo,
    literal: str,
    terms: tuple[str, ...],
    folder_tokens: Callable[[str], tuple[str, ...]],
    repeats: dict[str, int],
    filename_only: bool,
) -> Hit | None:
    if literal == normalize(file.name):
        return Hit(file, "Exact filename", 0)
    if literal == normalize(file.path.stem):
        return Hit(file, "Exact stem", 1)
    name = tokens(file.name)
    if f" {' '.join(terms)} " in f" {' '.join(name)} ":
        return Hit(file, "Exact phrase in filename", 2)
    if repeats:

        def covered(candidates: tuple[str, ...]) -> bool:
            return all(
                sum(bool(_quality(term, (word,))) for word in candidates) >= count
                for term, count in repeats.items()
            )

        if not covered(name):
            if filename_only:
                return None
            path_words = name + folder_tokens(str(file.parent))
            if covered(path_words) and all(_quality(t, path_words) for t in terms):
                return Hit(file, "Matching path component", 8)
            return None
    scores = [_quality(term, name) for term in terms]
    if min(scores) == 3:
        return Hit(file, "Exact filename tokens", 3)
    if min(scores) == 2:
        if name and name[0].startswith(terms[0]):
            return Hit(file, "Filename prefix", 4)
        return Hit(file, "Matching filename terms", 5)
    if min(scores):
        return Hit(file, "Partial filename", 6)
    missing = [term for term, score in zip(terms, scores, strict=True) if not score]
    if all(_quality(term, folder_tokens(file.parent.name)) for term in missing):
        return Hit(file, "Parent folder", 7)
    if all(_quality(term, folder_tokens(str(file.parent))) for term in missing):
        return Hit(file, "Matching path component", 8)
    return None


def search(
    files: Iterable[FileInfo],
    query: str,
    *,
    limit: int = 20,
    extensions: Iterable[str] = (),
    cancel: Event | None = None,
    filename_only: bool = False,
    available: Callable[[FileInfo], bool] | None = None,
) -> Results:
    if limit < 1:
        raise ValueError("Limit must be positive")
    terms = query_terms(query)
    literal = normalize(query.strip())
    repeats = {t: terms.count(t) for t in set(terms) if terms.count(t) > 1}
    suffixes = {ext.lstrip(".").casefold() for ext in extensions}
    folder_tokens = lru_cache(maxsize=256)(tokens)
    result = Results()

    def matches() -> Iterator[Hit]:
        for file in files:
            if cancel is not None and cancel.is_set():
                result.cancelled = True
                break
            if suffixes and file.extension[1:].casefold() not in suffixes:
                continue
            hit = _rank(file, literal, terms, folder_tokens, repeats, filename_only)
            if hit is None or (filename_only and hit.rank >= 7):
                continue
            if available and not available(file):
                result.unavailable += 1
                continue
            result.total += 1
            yield hit

    result.hits = heapq.nsmallest(
        limit,
        matches(),
        key=lambda hit: (
            hit.rank,
            len(hit.file.name),
            normalize(hit.file.name),
            str(hit.file.path),
        ),
    )
    return result
