"""Fixed single-target relevance judgments over a synthetic file collection."""

from pathlib import Path

from hintleaf.core.models import FileInfo
from hintleaf.search import search

# Each tuple identifies one intended file and the clues its owner remembers.
LABELS = [
    (
        "Cloud Computing Module 4.pdf",
        ["cloud mod 4", "computing cloud", "Cloud Computing Module 4.pdf"],
    ),
    ("cloud_computing_notes.pdf", ["cloud notes", "computing notes"]),
    (
        "Machine-Learning-Notes.docx",
        ["machine learning", "learn notes", "learning docx"],
    ),
    ("AI Notes.pdf", ["AI notes", "notes ai", "ai"]),
    ("ML Notes.pdf", ["ML notes"]),
    ("OS Notes.pdf", ["os notes"]),
    ("CN Basics.txt", ["CN"]),
    ("DB Intro.md", ["DB"]),
    ("IP Handbook.pdf", ["IP"]),
    ("C Primer.pdf", ["C"]),
    ("R Primer.pdf", ["R"]),
    ("C++ Fundamentals.pdf", ["C++"]),
    ("C# Programming.pdf", ["C#"]),
    ("Module 4.pdf", ["module 4", "4 module"]),
    ("Module 40.pdf", ["module 40"]),
    ("Module 5.pdf", ["MODULE 5"]),
    ("College/IA_1.txt", ["ia 1"]),
    ("College/IA.2.txt", ["ia 2"]),
    ("Systems/GFS-SQL-2026.PDF", ["GFS", "SQL", "2026", "systems 2026"]),
    ("Python_Programs.py", ["python", "ytho"]),
    ("ಕನ್ನಡ ಸಾಹಿತ್ಯ.pdf", ["ಕನ್ನಡ", "ಸಾಹಿತ್ಯ"]),
    ("ಕನ್ನಡ English.md", ["ಕನ್ನಡ english"]),
    ("Café.md", ["cafe\u0301"]),
    ("Networks/Unit/Overview.txt", ["networks", "overview unit"]),
    ("Physics/Overview.txt", ["physics overview"]),
    ("Straße.txt", ["STRASSE"]),
]
DISTRACTORS = [
    "Brain Notes.pdf",
    "Module 3.pdf",
    "Cloudy.md",
    "IA_11.txt",
    "Aims.txt",
    "College/SQL.txt",
    "English.pdf",
    "ML.pdf",
    "20260.pdf",
]
ABSENT = ["module 41", "IA 3", "JavaScript", "cloud absent", "2027", "C++ SQL"]


def evaluate() -> None:
    paths = [name for name, _ in LABELS] + DISTRACTORS
    files = [FileInfo(Path(name), 0, 0, 0, None) for name in paths]
    ranks = []
    for name, queries in LABELS:
        for query in queries:
            matches = [
                hit.file.path for hit in search(files, query, limit=len(paths)).hits
            ]
            rank = matches.index(Path(name)) + 1 if Path(name) in matches else 0
            ranks.append(rank)
            if rank != 1:
                print(query, "expected", name, "rank", rank, "first", matches[:1])
    print("files", len(paths), "positive queries", len(ranks))
    for k in (1, 3):
        print(f"Top {k}", sum(0 < r <= k for r in ranks), "/", len(ranks))
    print("MRR", sum(1 / r for r in ranks if r) / len(ranks))
    print("Absent false hits", {q: search(files, q).total for q in ABSENT})


if __name__ == "__main__":
    evaluate()
