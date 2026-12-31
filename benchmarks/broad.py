"""Linux full-count latency and optional cProfile breakdown. Use a fresh process."""

import argparse
import cProfile
import os
import pstats
import resource
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from hintleaf.storage.content import content_search
from hintleaf.storage.indexer import indexed_search, refresh
from hintleaf.storage.ranked import ranked_search


def run(root: Path, profile: bool) -> None:
    for i in range(3000):
        (root / f"lecture {i}.txt").write_text(f"Shared curriculum {i}")
    refresh(root, content=True)
    for engine, query in [
        (indexed_search, "lecture"),
        (content_search, "shared curriculum"),
        (ranked_search, "shared curriculum"),
    ]:
        if profile:
            profiler = cProfile.Profile()
            profiler.runcall(engine, query)
            pstats.Stats(profiler).strip_dirs().sort_stats("cumtime").print_stats(25)
            continue
        expected = None
        for limit in (3000, 10, 20):
            samples = []
            for _ in range(20):
                start = perf_counter()
                result = engine(query, limit=limit)
                samples.append((perf_counter() - start) * 1000)
                assert result.total == 3000 and len(result.hits) == limit
                names = [h.file.name for h in result.hits]
                if expected is None:
                    expected = names
                assert expected[:limit] == names
            print(
                engine.__name__,
                limit,
                round(median(samples), 2),
                round(sorted(samples)[18], 2),
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        os.environ["HINTLEAF_INDEX"] = str(Path(tmp) / "index.db")
        run(Path(tmp), args.profile)
