"""Run with either installed Hintleaf version. Labels identify a specific heading."""

import os
from importlib.metadata import version
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from hintleaf.storage.content import content_search
from hintleaf.storage.indexer import refresh

TOPICS = (
    "Google File System Architecture",
    "Cloud Computing Design Challenges",
    "Pumping Lemma for CFL",
    "Turing Machine Transition Function",
    "Patent Registration Procedure",
    "Copyright Registration",
    "ಕನ್ನಡ ಸಾಹಿತ್ಯ",
    "ಕನ್ನಡ Cloud Architecture",
    "C++ Module 4",
    "C# Module 40",
    "Memory Memory Models",
    "SQL Transaction Isolation",
)
# Queries and expected document numbers are deliberately separate.
EXTRA = [
    ("Transition Function Turing", 3),
    ("CFL Pumping Lemma", 2),
    ("Registration Procedure", 4),
    ("ಕನ್ನಡ Architecture", 7),
    ("Design Challenges", 1),
    ("SQL Isolation", 11),
]
ABSENT = ("Patent Workflow", "C++ Module 40", "ಕನ್ನಡ Module", "Memory Memory Memory")


def run(root: Path) -> None:
    baseline = version("hintleaf") == "0.2.0"
    if not baseline:
        from hintleaf.storage.ranked import ranked_search
    for i, topic in enumerate(TOPICS):
        (root / f"unit{i}.md").write_text(
            f"# Lecture {i}\n## {topic}\nExamples for class.\n", encoding="utf-8"
        )
        (root / f"other{i}.md").write_text(
            f"# Review\nSee {topic} in the syllabus.\n\n```\n# {topic}\n```",
            encoding="utf-8",
        )
    refresh(root, content=True)
    for scope in ["literal"] if baseline else ["combined", "heading"]:
        samples = []
        ranks = []
        references = 0

        def lookup(query: str, scope: str = scope):
            if baseline:
                return content_search(query)
            return ranked_search(query, scope=scope)

        for query, expected in [
            *((topic, i) for i, topic in enumerate(TOPICS)),
            *EXTRA,
        ]:
            start = perf_counter()
            hits = lookup(query).hits
            samples.append(1000 * (perf_counter() - start))
            rank = next(
                (
                    i
                    for i, h in enumerate(hits, 1)
                    if h.file.name == f"unit{expected}.md"
                ),
                0,
            )
            ranks.append(rank)
            if rank != 1:
                print(scope, query, "rank", rank)
            if rank and not baseline:
                hit = hits[rank - 1]
                references += int(
                    hit.line == 2
                    and hit.hierarchy[-1] == TOPICS[expected]
                    and hit.excerpts[0][1] == TOPICS[expected]
                )
        print(
            scope,
            len(ranks),
            "top1",
            ranks.count(1),
            "top3",
            sum(0 < r <= 3 for r in ranks),
            "MRR",
            sum(1 / r for r in ranks if r) / len(ranks),
            "references",
            references,
            "false positives",
            sum(bool(lookup(q).total) for q in ABSENT),
            "median ms",
            round(median(samples), 3),
        )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        os.environ["HINTLEAF_INDEX"] = str(Path(tmp) / "index.db")
        root = Path(tmp) / "lectures"
        root.mkdir()
        run(root)
