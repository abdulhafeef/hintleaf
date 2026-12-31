from io import BytesIO
from zipfile import ZipFile

import pytest

from hintleaf.storage.indexer import refresh
from hintleaf.storage.ranked import ranked_search


def test_markdown(folder):
    (folder / "a.md").write_text(
        "Course\n======\n## ಕನ್ನಡ AI ##\nNotes on C++\n\n"
        "~~~py\n# Pretend\n~~~\nNext\n-----\nC# example\n"
        "```\n## Fake\n```\n"
    )
    refresh(folder, content=True)
    hit = ranked_search("c++").hits[0]
    assert hit.line == 4 and hit.hierarchy == ("Course", "ಕನ್ನಡ AI")
    assert hit.relative == "a.md"
    assert ranked_search("ಕನ್ನಡ AI", scope="heading").hits[0].line == 3
    assert ranked_search("C#").hits[0].hierarchy == ("Course", "Next")
    for name in ["Pretend", "Fake"]:
        assert not ranked_search(name, scope="heading").hits
        assert ranked_search(name, scope="document").hits


def test_ranking(folder):
    for name, text in {
        "a.md": "# file noisy system",
        "b.txt": "file system is great",
        "c.md": "# File system",
        "d.txt": "File other other system",
        "e.txt": "File file system",
        "f.txt": "PROPER HEADING\n\nnot heading",
    }.items():
        (folder / name).write_text(text)
    refresh(folder, content=True)
    hits = ranked_search("File system", scope="document").hits
    assert hits[0].file.name == "c.md"
    assert [h.file.name for h in hits[-2:]] == ["a.md", "d.txt"]
    assert ranked_search("file file", scope="document").total == 1
    assert (
        ranked_search("proper", scope="heading").hits[0].reason.startswith("Heuristic")
    )
    assert not ranked_search("not heading", scope="heading").hits
    assert not ranked_search("file", scope="filename").hits
    with pytest.raises(ValueError):
        ranked_search(" ")


def test_word_structure(folder):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with ZipFile(folder / "a.docx", "w") as z:
        z.writestr(
            "word/styles.xml",
            f'<w:styles xmlns:w="{w}">'
            '<w:style w:styleId="Custom"><w:pPr><w:outlineLvl w:val="1"/>'
            "</w:pPr></w:style></w:styles>",
        )
        items = [
            ("Title", "Course"),
            ("Heading1", "Cloud"),
            ("Custom", "Topic"),
            ("Unknown", "Evidence"),
        ]
        body = "".join(
            f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
            f"<w:r><w:t>{text}</w:t></w:r></w:p>"
            for style, text in items
        )
        z.writestr(
            "word/document.xml", f'<w:document xmlns:w="{w}">{body}</w:document>'
        )
    refresh(folder, content=True)
    hit = ranked_search("evidence").hits[0]
    assert hit.hierarchy == ("Course", "Cloud", "Topic")
    assert hit.excerpts[0][0] == "Paragraph 4 (Unknown)"
    assert ranked_search("course", scope="heading").hits[0].reason.startswith("Title")
    assert not ranked_search("evidence", scope="heading").hits


def test_outline(folder):
    pdf = pytest.importorskip("pypdf")
    from tests.test_extraction import pdf_bytes

    writer = pdf.PdfWriter(clone_from=BytesIO(pdf_bytes()))
    writer.add_outline_item("Google File System", 0)
    writer.add_outline_item("Misleading", 4)
    writer.write(str(folder / "notes.pdf"))
    refresh(folder, content=True)
    hit = ranked_search("Google", scope="heading").hits[0]
    assert hit.excerpts[0][0] == "Page 1"
    assert not ranked_search("misleading").hits
    assert ranked_search("again").hits[0].excerpts[0][0] == "Page 5"
    assert ranked_search("missing").notes


def test_retention_and_distant_terms(folder, tmp_path):
    private = tmp_path / "metadata"
    private.mkdir()
    for root in (folder, private):
        (root / "notes.md").write_text("Café " + "x " * 2000 + "ಕನ್ನಡ")
    refresh(folder, content=True)
    refresh(private)
    result = ranked_search("CAFÉ ಕನ್ನಡ", scope="document")
    assert result.total == 1 and result.hits[0].file.parent == folder.resolve()
    snippet = result.hits[0].excerpts[0][1]
    assert len(snippet) < 100 and "Café" in snippet and "ಕನ್ನಡ" in snippet
    refresh(folder)
    assert not ranked_search("Café").hits


def test_multiline_counts_and_metadata(folder):
    (folder / "topic.md").write_text("# Intro\nTopic once\n\nTopic twice")
    refresh(folder, content=True)
    hit = ranked_search("topic", scope="combined").hits[0]
    assert hit.matching_parts == 2 and len(hit.excerpts) == 1
    assert hit.match_type == "paragraph" and hit.line == 2
    assert hit.rank == 0
    assert ranked_search("topic", scope="filename").total == 1
    assert ranked_search("topic", scope="combined").total == 1
    assert ranked_search("topic", scope="document", extensions=["pptx"]).notes
