"""Independent filename and exact document/reference judgments."""

import os
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

from samples import docx, pdf

from hintleaf.core.scanner import scan
from hintleaf.search import search
from hintleaf.storage.content import content_search
from hintleaf.storage.database import database, location
from hintleaf.storage.indexer import indexed_search, refresh, remove

# Each query has one intended first choice. Distractors can also match.
NAMES = {
    "AI_2025.PDF": ["ai 2025", "2025 AI", "AI pdf"],
    "ML-lab.md": ["ml lab", "lab ml"],
    "CN lab 7.pdf": ["CN 7", "7 lab cn"],
    "DB-Module-6.txt": ["module 6", "6 DB"],
    "DB Module 60.txt": ["module 60"],
    "Lecture.C++.txt": ["C++", "lecture c++"],
    "Lecture.C#.txt": ["C#", "C# lecture"],
    "11.pdf": ["11", "11.PDF"],
    "Compiler Design.PDF": ["design compiler", "compiler pdf"],
    "Compiler Design.md": ["compiler md"],
    "Echo Echo.txt": ["echo echo"],
    "ಗೀತೆ English.txt": ["English ಗೀತೆ", unicodedata.normalize("NFD", "ಗೀತೆ")],
    "ಭಾಷೆ OS.pdf": ["OS ಭಾಷೆ"],
    "Networks/Final/Guide.md": ["networks final guide", "networks guide"],
    "Networking/Final/Guide.md": ["networking guide"],
    "Biology.txt": ["biology"],
    "Systems/Kernel-Guide.MD": ["kernel systems", "kernel guide md"],
}
DISTRACTORS = [
    "111.pdf",
    "Echo.txt",
    "Biology/entry.txt",
    "CN lab 70.pdf",
    "Compiler Designer.txt",
    "Brain_2025.pdf",
    "Aim.pdf",
    "Lecture.C.txt",
]
ABSENT = ["module 66", "ml AI", "C# .pdf", "7 CN guide", "12", "ಕವಿತೆ", "chemistry"]


def names(root: Path) -> None:
    for name in [*NAMES, *DISTRACTORS]:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    files = scan([root]).files
    refresh(root)
    ranks = []
    queries = 0

    def retrieve(query: str) -> list[str]:
        nonlocal queries
        a = search(files, query, limit=len(files))
        b = indexed_search(query, limit=len(files))
        assert a == b, query
        queries += 1
        return [str(hit.file.path.relative_to(root)) for hit in a.hits]

    for name, clues in NAMES.items():
        for clue in clues:
            found = retrieve(clue)
            rank = found.index(name) + 1 if name in found else 0
            ranks.append(rank)
            if rank != 1:
                print("Weak", clue, rank, found[:3])
    false_hits = [q for q in ABSENT if retrieve(q)]
    print(
        "Name queries",
        len(ranks),
        "top1",
        ranks.count(1),
        "top3",
        sum(0 < r <= 3 for r in ranks),
        "MRR",
        sum(1 / r for r in ranks if r) / len(ranks),
        "absent",
        len(ABSENT),
        "false hits",
        false_hits,
        "parity",
        queries,
    )
    remove(root)


def documents(root: Path, restricted: Path) -> None:
    root.mkdir()
    restricted.mkdir()
    data = {
        "net.txt": (
            "prefix " * 4000 + "Network routing. Network routing. C++ & C#"
        ).encode(),
        "intro.md": "# Network routing\nಕನ್ನಡ routing notes\nNetwork theory".encode(),
        "class.pdf": pdf(
            ["Network routing", None, "", "Network theory", "Network routing again"]
        ),
        "lab.docx": docx(
            [
                "Network theory",
                "",
                "ಕನ್ನಡ routing notes",
                "Network routing",
                "Network routing",
            ]
        ),
        "extra.txt": b"Neural networks and mathematics",
    }
    for name, body in data.items():
        (root / name).write_bytes(body)
    hidden = restricted / "private.txt"
    hidden.write_bytes(data["net.txt"])
    refresh(restricted)
    refresh(root, content=True)
    with database(location()) as db:
        assert [
            r[0]
            for r in db.execute(
                "SELECT status FROM passages WHERE page IS NOT NULL ORDER BY page"
            )
        ] == ["ok", "image-only", "empty", "ok", "ok"]
    # Exact sets of (filename, reference), with original-case excerpt checks.
    expected = {
        "Network routing": {
            "net.txt": ["Text"],
            "intro.md": ["Text"],
            "class.pdf": ["Page 1", "Page 5"],
            "lab.docx": ["Paragraph 4", "Paragraph 5"],
        },
        "Network theory": {
            "intro.md": ["Text"],
            "class.pdf": ["Page 4"],
            "lab.docx": ["Paragraph 1"],
        },
        "ಕನ್ನಡ routing notes": {"intro.md": ["Text"], "lab.docx": ["Paragraph 3"]},
        "C++ & C#": {"net.txt": ["Text"]},
        "Neural networks": {"extra.txt": ["Text"]},
        "routing theory": {},
        "Networked systems": {},
        "ಕಂಪ್ಯೂಟರ್": {},
    }
    docs = refs = 0
    for phrase, matches in expected.items():
        hits = content_search(phrase.casefold(), passages=10).hits
        observed = {h.file.name: [label for label, _ in h.excerpts] for h in hits}
        assert observed == matches, (phrase, observed)
        docs += len(hits)
        for hit in hits:
            assert hit.matching_parts == len(hit.excerpts)
            for _, snippet in hit.excerpts:
                assert phrase in snippet and len(snippet) < 250
                refs += 1
    print(
        "Exact document sets",
        len(expected),
        "including",
        sum(not m for m in expected.values()),
        "absent. Document hits",
        docs,
        "references and excerpts",
        refs,
    )
    assert all((root / name).read_bytes() == body for name, body in data.items())
    (root / "net.txt").write_text("changed")
    assert not content_search("C++").hits
    (root / "class.pdf").unlink()
    assert content_search("Network routing").total == 2
    print("Changed, deleted and metadata-only copy excluded")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        os.environ["HINTLEAF_INDEX"] = str(base / "test.db")
        names(base / "collection")
        documents(base / "sources", base / "restricted")
