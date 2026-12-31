"""Linux foreground watcher measurements. One synthetic collection per process."""

import argparse
import os
import resource
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, process_time, sleep
from unittest.mock import patch

from hintleaf import sync
from hintleaf.storage.indexer import indexed_search, refresh


def rss() -> int:
    return int(
        next(
            line.split()[1]
            for line in Path("/proc/self/status").read_text().splitlines()
            if line.startswith("VmRSS:")
        )
    )


def run(root: Path, count: int, interval: float, seconds: float) -> None:
    root.mkdir()
    nested = root / "nested"
    nested.mkdir()
    for i in range(count):
        (nested / f"item{i}.txt").write_text("lecture")
    refresh(root)
    (root / "offline.txt").touch()
    stop = Event()
    notices = Queue()
    samples = 0
    original = sync.snapshot

    def poll(cancel, *args):
        nonlocal samples
        samples += 1
        return original(cancel, *args)

    def observe(message):
        notices.put((monotonic(), message))

    def await_sync(start):
        while True:
            at, message = notices.get(timeout=90)
            if message.startswith("Synchronized"):
                print(message, end=" ")
                return round(at - start, 3)

    with patch.object(sync, "snapshot", poll):
        worker = Thread(
            target=sync.watch,
            args=(stop,),
            kwargs=dict(interval=interval, notify=observe),
        )
        start = monotonic()
        worker.start()
        try:
            print(count, "startup seconds", await_sync(start))
            assert indexed_search("offline").total == 1
            start = monotonic()
            cpu = process_time()
            before = samples
            sleep(seconds)
            used = process_time() - cpu
            elapsed = monotonic() - start
            print(
                f"idle {elapsed:.2f}s CPU {100 * used / elapsed:.4f}%",
                "samples started",
                samples - before,
                "resident KiB",
                rss(),
                flush=True,
            )
            item = nested / "item0.txt"
            start = monotonic()
            item.write_text("modified once")
            print("single", await_sync(start))
            start = monotonic()
            for n in range(50):
                item.write_text(str(n))
            print("burst", await_sync(start))
            start = monotonic()
            for i in range(100):
                (root / f"new{i}").touch()
                (nested / f"item{i}.txt").rename(nested / f"renamed{i}.txt")
            print("bulk", await_sync(start))
            assert indexed_search("renamed").total == 100
            start = monotonic()
            nested.rename(root / "moved")
            print("nested", await_sync(start))
            assert indexed_search("moved").total == count
        finally:
            stop.set()
            worker.join(10)
            assert not worker.is_alive()
    print("peak KiB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("count", type=int, choices=[1000, 10000, 25000])
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--interval", type=float, default=5)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        os.environ["HINTLEAF_INDEX"] = str(Path(folder) / "index.db")
        run(Path(folder) / "notes", args.count, args.interval, args.seconds)
