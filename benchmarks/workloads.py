"""Linux broad-query timings. Use a fresh process per run."""

import os
import resource
from collections.abc import Callable
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from samples import docx, pdf

from hintleaf.search import Results
from hintleaf.storage import content, indexer
from hintleaf.storage.database import location


def timed(label: str, operation: Callable[[], Results], expected: int) -> None:
    samples = []
    for _ in range(20):
        start = perf_counter()
        result = operation()
        samples.append((perf_counter() - start) * 1000)
        assert result.total == expected and not result.unavailable
    # Instrument one extra run so counters do not distort the timing.
    with (
        patch.object(content, "fingerprint", wraps=content.fingerprint) as hashes,
        patch.object(content, "permitted", wraps=content.permitted) as docs,
        patch.object(indexer, "permitted", wraps=indexer.permitted) as names,
    ):
        result = operation()
        print(
            label,
            f"{median(samples):.3f}/{sorted(samples)[18]:.3f} ms",
            "verified",
            names.call_count + docs.call_count,
            "hashes",
            hashes.call_count,
            "parts",
            result.hits[0].matching_parts if result.hits else 0,
        )


def run(root: Path) -> None:
    notes = root / "notes"
    notes.mkdir()
    for i in range(3000):
        group = "algebra" if i < 100 else "geometry"
        (notes / f"lecture {group} {i}.txt").write_text(f"Shared curriculum {i}")
    aliases = root / "aliases"
    aliases.mkdir()
    source = aliases / "original.txt"
    source.write_text("Reusable reference " + "x" * 131072)
    for i in range(99):
        (aliases / f"copy{i}.txt").hardlink_to(source)
    (root / "large.pdf").write_bytes(
        pdf(["PDF chapter on storage design\n" * 35] * 290)
    )
    (root / "large.docx").write_bytes(docx(["Word section on indexing. " * 37] * 1000))
    start = perf_counter()
    indexer.refresh(root, content=True)
    print("index ms", round((perf_counter() - start) * 1000, 2))
    start = perf_counter()
    indexer.refresh()
    print("refresh ms", round((perf_counter() - start) * 1000, 2))
    for q, n in [
        ("unlisted", 0),
        ("lecture 2999", 1),
        ("algebra", 100),
        ("lecture", 3000),
    ]:
        timed(q, lambda q=q: indexer.indexed_search(q), n)
    for q, n in [
        ("shared curriculum", 3000),
        ("reusable reference", 100),
        ("PDF chapter", 1),
        ("Word section", 1),
    ]:
        timed(q, lambda q=q: content.content_search(q), n)
    print("DB bytes", location().stat().st_size)
    print(
        next(
            s
            for s in Path("/proc/self/status").read_text().splitlines()
            if s.startswith("VmHWM:")
        )
    )
    print(
        "largest child RSS KiB", resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        os.environ["HINTLEAF_INDEX"] = str(Path(tmp) / "index.sqlite3")
        run(Path(tmp))
