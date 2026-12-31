"""Linux polling and bulk refresh cost. Run one collection size per process."""

import argparse
import os
import resource
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter, process_time

from hintleaf.storage.database import location
from hintleaf.storage.indexer import indexed_search, refresh
from hintleaf.sync import snapshot, watch


def run(root: Path, count: int) -> None:
    for i in range(count):
        (root / f"lecture{i}.md").write_text("notes")
    refresh(root)
    before = location().stat().st_size
    stop = Event()
    start = process_time()
    wall = perf_counter()
    for _ in range(3):
        assert len(snapshot(stop)) == count
        stop.wait(1)
    print(
        "idle 1s polling CPU %",
        round(100 * (process_time() - start) / (perf_counter() - wall), 2),
    )
    for i in range(count // 10):
        (root / f"lecture{i}.md").rename(root / f"module{i}.md")
    start = perf_counter()
    watch(stop, once=True)
    print(
        "10% rename sync ms including 500ms settle",
        round((perf_counter() - start) * 1000, 2),
    )
    assert indexed_search("module").total == count // 10
    print(
        "bytes before/after",
        before,
        location().stat().st_size,
        "peak KiB",
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("count", type=int, choices=(1000, 10000))
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        os.environ["HINTLEAF_INDEX"] = str(Path(tmp) / "index.db")
        run(Path(tmp), args.count)
