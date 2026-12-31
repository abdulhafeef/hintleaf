"""Interleave a baseline interpreter and current installation on one read-only index."""

import argparse
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from hintleaf.storage.content import content_search
from hintleaf.storage.indexer import indexed_search, refresh


def sample() -> None:
    root = Path(os.environ["HINTLEAF_INDEX"]).parent / "collection"
    if not root.exists() and os.getenv("HINTLEAF_SYNTHETIC") == str(root):
        root.mkdir()
        for i in range(3000):
            (root / f"lecture {i}.txt").write_text(f"shared curriculum {i}")
        refresh(root, content=True)
    times = []
    for engine, query in [
        (indexed_search, "lecture"),
        (content_search, "shared curriculum"),
    ]:
        start = perf_counter()
        assert engine(query).total == 3000
        times.append((perf_counter() - start) * 1000)
    print(version("hintleaf"), *times)


def compare(old: str) -> None:
    with TemporaryDirectory() as temp:
        index = Path(temp) / "index.db"
        durations = {}
        for i in range(8):
            for python in (
                [old, sys.executable] if i % 2 == 0 else [sys.executable, old]
            ):
                output = subprocess.check_output(
                    [python, __file__, "--sample"],
                    text=True,
                    env={
                        **os.environ,
                        "HINTLEAF_INDEX": str(index),
                        "HINTLEAF_SYNTHETIC": str(index.parent / "collection"),
                    },
                )
                label, names, documents = output.split()
                side = "baseline" if python == old else "current"
                durations.setdefault(f"{side} {label}", []).append(
                    (float(names), float(documents))
                )
        for label, runs in durations.items():
            print(
                label,
                "ms names, text",
                *[round(median(series), 3) for series in zip(*runs, strict=True)],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--old-python")
    mode.add_argument("--sample", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.sample:
        if not os.getenv("HINTLEAF_SYNTHETIC"):
            parser.error("Internal command")
        sample()
    else:
        compare(args.old_python)
