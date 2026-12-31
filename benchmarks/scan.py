"""Linux benchmark. Run once per file count in a fresh Python process."""

import argparse
import resource
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from hintleaf.core.identity import find_duplicates
from hintleaf.core.scanner import scan


def measure(count: int) -> None:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for i in range(count):
            directory = root / str(i // 100)
            if i % 100 == 0:
                directory.mkdir()
            (directory / f"{i}.txt").write_bytes(f"{i // 2:08d}".encode())

        start = perf_counter()
        result = scan([root])
        scanned = perf_counter()
        report = find_duplicates(result.files)
        finished = perf_counter()
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        assert not result.errors and not report.errors
        assert len(result.files) == report.hashed == count
        assert len(report.groups) == count // 2
        print(
            f"{count} files, {result.directories} directories, "
            f"{len(report.groups)} pairs, scan {scanned - start:.4f}s, "
            f"comparison {finished - scanned:.4f}s, peak RSS {peak / 1024:.2f} MiB"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int, choices=[100, 1000, 10000])
    measure(parser.parse_args().count)
