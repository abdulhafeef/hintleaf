"""A document version is identified by its SHA-256 and extractor version."""

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Limits:
    size: int = 16 * 1024 * 1024
    characters: int = 1_000_000
    pages: int = 300
    expanded: int = 32 * 1024 * 1024
    seconds: float = 15.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.seconds) or (
            min(self.size, self.characters, self.pages, self.expanded, self.seconds)
            <= 0
        ):
            raise ValueError("Extraction limits must be positive")


@dataclass(slots=True)
class Passage:
    text: str
    page: int | None = None
    paragraph: int | None = None
    section: str | None = None
    status: str = "ok"
    level: int | None = None
    heading: str | None = None


@dataclass
class Document:
    status: str
    passages: list[Passage] = field(default_factory=list)
    warning: str | None = None


DEFAULT_LIMITS = Limits()
