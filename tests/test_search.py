from pathlib import Path
from threading import Event

import pytest

from hintleaf.cli import main
from hintleaf.core.models import FileInfo
from hintleaf.search import search, tokens


def records(*names):
    return [FileInfo(Path("/data") / name, 0, 0, 0, None) for name in names]


@pytest.mark.parametrize(
    "term",
    ["AI", "ML", "OS", "CN", "DB", "IP", "C", "R", "C++", "C#", "GFS", "SQL", "2026"],
)
def test_terms(term):
    files = records(f"{term} Notes.PDF", "brain notes.pdf", "Crash.txt", "20260.pdf")
    assert search(files, term.lower()).total == 1


@pytest.mark.parametrize(
    ("query", "best"),
    [
        ("cloud mod 4", "Cloud Computing Module 4.pdf"),
        ("module 4", "Module 4.pdf"),
        ("4 module", "Module 4.pdf"),
        ("machine learning", "Machine-Learning-Notes.docx"),
        ("AI notes", "AI Notes.pdf"),
        ("ಕನ್ನಡ AI", "ಕನ್ನಡ AI.pdf"),
        ("C++", "C++ Fundamentals.pdf"),
        ("C#", "C# Programming.pdf"),
        ("IA 1", "IA_1.txt"),
        ("IA 2", "IA.2.txt"),
        ("python", "Python_Programs.py"),
        ("uting", "Cloud Computing Module 4.pdf"),
    ],
)
def test_first(query, best):
    files = records(
        "Module 40.pdf",
        "Module 4.pdf",
        "AI Notes.pdf",
        "Brain Notes.pdf",
        "Machine-Learning-Notes.docx",
        "Cloud Computing Module 4.pdf",
        "ಕನ್ನಡ AI.pdf",
        "C++ Fundamentals.pdf",
        "C# Programming.pdf",
        "IA_1.txt",
        "IA.2.txt",
        "Python_Programs.py",
    )
    assert search(files, query).hits[0].file.name == best


def test_ranking():
    files = records(
        "bioCloud.txt",
        "cloudy.txt",
        "cloud report.txt",
        "cloud.txt",
        "cloud",
        "cloud/f.pdf",
        "cloud/a/f.pdf",
    )
    result = search(files, "cloud")
    assert [h.rank for h in result.hits] == [0, 1, 2, 4, 6, 7, 8]
    assert search(files, "cloud missing").total == 0
    assert search(files, "cloud f").total == 2
    assert search(files, ".PDF").total == 2


def test_unicode_and_ties():
    files = records("a/café.txt", "b/cafe\u0301.txt", "c/café.txt")
    assert tokens("Straße") == tokens("STRASSE")
    assert search(files, "CAFÉ").total == 3
    assert search(files, "café") == search(reversed(files), "café")
    assert search(files, "café", extensions=["md"]).total == 0


def test_cancel():
    event = Event()
    event.set()
    assert search(records("x"), "x", cancel=event).cancelled


def test_direct(tmp_path, capsys):
    for name in (
        "notes.pdf",
        "other notes.PDF",
        "notes.md",
        ".notes.pdf",
        "ignore notes.pdf",
    ):
        (tmp_path / name).touch()
    roots = ["--root", str(tmp_path)] * 2
    assert (
        main(
            [
                "search",
                "notes",
                *roots,
                "--ext",
                "pdf",
                "--exclude",
                "ignore*",
                "--limit",
                "1",
                "--explain",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "Exact stem" in out and "Matches: 2 | Displayed: 1" in out
    assert main(["search", "absent-xyz", *roots]) == 0
    assert "Matches: 0" in capsys.readouterr().out
    assert main(["search", "notes", "--root", str(tmp_path / "missing")]) == 1
    for args in [["  "], ["notes", "--limit", "0"]]:
        with pytest.raises(SystemExit):
            main(["search", *args, *roots])
