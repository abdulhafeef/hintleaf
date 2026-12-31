"""Pre-publication ranking, PDF and authorization regressions."""

import os

import pytest

from hintleaf.storage import ranked
from hintleaf.storage.indexer import indexed_search, refresh
from hintleaf.storage.ranked import ranked_search


def test_combined_preserves_stronger_name_and_repeated_terms(folder):
    first = folder / "cloud storage guide.txt"
    first.write_text("storage in cloud")
    (folder / "cloud storage study.txt").write_text("ordinary")
    (folder / "cloud cloud.txt").write_text("cloud")
    refresh(folder, content=True)
    hits = ranked_search("cloud storage").hits
    assert all(h.rank == 4 for h in hits)
    assert next(h for h in hits if h.file.name == first.name).excerpts
    assert indexed_search("cloud cloud").total == 1
    assert ranked_search("cloud cloud", scope="filename").total == 1


def test_per_copy_rank_and_authorization(folder, tmp_path, monkeypatch):
    restricted = tmp_path / "private"
    restricted.mkdir()
    for name in (folder / "AI.md", folder / "other.md", restricted / "other.md"):
        name.write_text("# AI")
    refresh(folder, content=True)
    refresh(restricted)
    calls = []
    original = ranked._evidence

    def count(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(ranked, "_evidence", count)
    hits = ranked_search("AI").hits
    assert [(h.file.name, h.rank) for h in hits] == [("AI.md", 0), ("other.md", 2)]
    assert len(calls) == 1
    before = (folder / "other.md").stat()
    (folder / "other.md").write_text("# OS")
    os.utime(folder / "other.md", ns=(before.st_atime_ns, before.st_mtime_ns))
    assert ranked_search("AI", scope="heading").total == 1


def test_pdf_layout(folder):
    pytest.importorskip("pypdf")
    from benchmarks.pdf_layout import fixture

    for name, explicit in (("outline", True), ("plain", False)):
        (folder / f"{name}.pdf").write_bytes(fixture(explicit))
    refresh(folder, content=True)
    hits = ranked_search("Replica Placement", scope="heading").hits
    assert len(hits) == 2 and all(h.page == 2 for h in hits)
    assert {h.match_type for h in hits} == {
        "inferred pdf heading",
        "pdf outline heading",
    }
    for label in (
        "Table 3",
        "Figure",
        "Running Course Title",
        "Some emphasized words",
        "Table of Contents",
        "School of Computing",
        "Energy",
        "Sorting Algorithms",
    ):
        assert not ranked_search(label, scope="heading").hits
    assert ranked_search("Data Compression", scope="document").total == 2
    assert ranked_search("Data Compression", scope="heading").total == 1
