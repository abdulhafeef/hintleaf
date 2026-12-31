"""Conservative page-opening PDF candidates for the isolated pypdf worker."""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from .models import Passage


class Line(NamedTuple):
    text: str
    size: float
    x: float
    y: float
    bold: bool


@dataclass
class Layout:
    lines: list[Line] = field(default_factory=list)
    usable: bool = True

    def visit(self, text: str, cm: list, tm: list, font: Any, size: float) -> None:
        # Skip uncertain coordinates. Never let metadata break text extraction.
        if not self.usable or not text.strip() or len(self.lines) >= 60:
            return
        try:
            if (
                cm[:4] != [1, 0, 0, 1]
                or tm[:4] != [1, 0, 0, 1]
                or not font
                or len(text.strip().splitlines()) != 1
            ):
                self.usable = False
                return
            name = str(font.get("/BaseFont", "")).lower()
            self.lines.append(
                Line(
                    text.strip()[:256],
                    float(size),
                    float(tm[4] + cm[4]),
                    float(tm[5] + cm[5]),
                    "bold" in name or "black" in name,
                )
            )
        except (TypeError, ValueError, IndexError, AttributeError, OverflowError):
            self.usable = False

    def candidate(self, text: str, height: float) -> tuple[str, int] | None:
        if not self.usable or len(self.lines) < 4 or height <= 0:
            return None
        lines = self.lines
        # A running header may precede the first content line.
        index = 1 if lines[0].y > height * 0.92 else 0
        title = lines[index]
        body = lines[index + 1 :]
        if len(body) < 3 or not height * 0.62 < title.y <= height * 0.92:
            return None
        size, count = Counter(line.size for line in body).most_common(1)[0]
        if count < 3 or size <= 0 or title.size < 1.25 * size:
            return None
        if (
            title.y - body[0].y < 1.6 * size
            or any(
                line.y >= prev.y for prev, line in zip(lines, lines[1:], strict=False)
            )
            or any(abs(line.x - body[0].x) > size for line in body[:3])
        ):
            return None
        label = title.text
        if (
            label not in [s.strip() for s in text.splitlines()[:4]]
            or len(label) > 95
            or not 2 <= len(label.split()) <= 12
            or len(re.findall(r"[^\W\d_]", label)) < 5
            or re.match(
                r"(?i)^(?:fig(?:ure)?\.?|table|page|equation|contents)\b", label
            )
            or re.search(r"\.{2,}|\s{3,}|[=<>∑∫×÷|^*/]|[.!?;:,]$|\s\d+$", label)
            or any(
                s.text.casefold() in ("contents", "table of contents") for s in lines
            )
        ):
            return None
        number = re.match(r"^(\d+(?:\.\d+){0,4})[.)]?\s+", label)
        if not number and not title.bold:
            return None
        return label, 1 + number[1].count(".") if number else 1


def apply_candidates(
    passages: list[Passage], candidates: dict[int, tuple[str, int]]
) -> None:
    counts = Counter(label.casefold() for label, _ in candidates.values())
    for part in passages:
        if part.page in candidates and not part.heading:
            label, level = candidates[part.page]
            if counts[label.casefold()] == 1:
                part.heading = label
                part.level = level
                part.section = "inferred"
