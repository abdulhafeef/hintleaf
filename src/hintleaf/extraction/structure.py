"""Recognise headings only where source text or explicit metadata supports them."""

import re
from collections.abc import Iterator
from typing import NamedTuple


class Block(NamedTuple):
    line: int
    text: str
    level: int | None = None


def blocks(text: str, markdown: bool) -> Iterator[Block]:
    """Keep adjacent body lines together. Fences suppress heading recognition."""
    lines = text.splitlines()
    fence = ""
    body = []
    start = 1
    skip = False
    for i, line in enumerate(lines):
        if skip:
            skip = False
            continue
        title = line.strip()
        level = None
        if markdown:
            if fence:
                if re.fullmatch(
                    r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line
                ):
                    fence = ""
            elif match := re.match(r" {0,3}(`{3,}|~{3,})", line):
                fence = match[1]
            elif match := re.fullmatch(r" {0,3}(#{1,6})[ \t]+(.+)", line):
                title = re.sub(r"[ \t]+#+[ \t]*$", "", match[2]).strip()
                level = len(match[1])
            elif (
                title
                and not line.startswith(("    ", "\t"))
                and i + 1 < len(lines)
                and re.fullmatch(r" {0,3}(=+|-+)[ \t]*", lines[i + 1])
            ):
                level = 1 if "=" in lines[i + 1] else 2
                skip = True
        elif (
            len(title) <= 100
            and 2 <= len(title.split()) <= 10
            and title.isupper()
            and not title.endswith((".", "!", "?"))
            and (not i or not lines[i - 1].strip())
            and (i + 1 == len(lines) or not lines[i + 1].strip())
        ):
            level = 1
        if not title or level is not None:
            if body:
                yield Block(start, "\n".join(body))
                body.clear()
            if title:
                yield Block(i + 1, title, level)
        else:
            if not body:
                start = i + 1
            body.append(line)
    if body:
        yield Block(start, "\n".join(body))


def word_level(style: str, outline: str) -> int | None:
    if outline:
        return int(outline) + 1 if outline in tuple("012345678") else None
    if style.casefold() == "title":
        return 0
    match = re.fullmatch(r"heading ?([1-9])", style, re.I)
    return int(match[1]) if match else None


def bookmarks(reader) -> dict[int, list[tuple[int, str]]]:
    """A broken optional outline must not prevent ordinary page extraction."""
    result = {}

    def visit(entries, level):
        if level > 9:
            return
        for entry in entries:
            if isinstance(entry, list):
                visit(entry, level + 1)
            else:
                page = reader.get_destination_page_number(entry)
                if page is not None and page >= 0:
                    result.setdefault(page + 1, []).append((level, entry.title.strip()))

    try:
        visit(reader.outline, 1)
    except Exception:
        return {}
    return result
