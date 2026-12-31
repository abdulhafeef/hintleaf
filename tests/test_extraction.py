from io import BytesIO
from zipfile import ZipFile

import pytest

from hintleaf.extraction import extract
from hintleaf.extraction.models import Limits
from hintleaf.storage.content import content_search
from hintleaf.storage.indexer import refresh


def docx_bytes(xml):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return stream.getvalue()


def pdf_bytes(password=False):
    pytest.importorskip("pypdf")
    from pypdf import PdfWriter
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    for value in ("Google File System", "image", "", "GFS", "Google File System again"):
        page = writer.add_blank_page(width=300, height=300)
        if not value:
            continue
        resources = DictionaryObject()
        stream = DecodedStreamObject()
        if value == "image":
            image = DecodedStreamObject()
            image.set_data(b"\x80")
            for k, v in (
                ("/Type", "/XObject"),
                ("/Subtype", "/Image"),
                ("/ColorSpace", "/DeviceGray"),
            ):
                image[NameObject(k)] = NameObject(v)
            for k, v in (("/Height", 1), ("/Width", 1), ("/BitsPerComponent", 8)):
                image[NameObject(k)] = NumberObject(v)
            resources[NameObject("/XObject")] = DictionaryObject(
                {NameObject("/Picture"): image}
            )
            stream.set_data(b"q 100 0 0 100 0 0 cm /Picture Do Q")
        else:
            font = DictionaryObject(
                {
                    NameObject(k): NameObject(v)
                    for k, v in (
                        ("/Type", "/Font"),
                        ("/Subtype", "/Type1"),
                        ("/BaseFont", "/Helvetica"),
                    )
                }
            )
            resources[NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
            stream.set_data(f"BT /F1 12 Tf 20 200 Td ({value}) Tj ET".encode())
        page[NameObject("/Resources")] = resources
        page[NameObject("/Contents")] = stream
    if password:
        writer.encrypt("synthetic")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_pages(folder):
    data = pdf_bytes()
    doc = extract(data, "pdf")
    assert doc.status == "partial"
    assert [p.status for p in doc.passages] == [
        "ok",
        "image-only",
        "empty",
        "limited",
        "ok",
    ]
    assert [p.page for p in doc.passages] == [1, 2, 3, 4, 5]
    (folder / "Example.PDF").write_bytes(data)
    refresh(folder, content=True)
    result = content_search("Google File System", extensions=["pdf"], passages=2)
    assert result.total == 1
    assert result.hits[0].matching_parts == 2
    assert [r[0] for r in result.hits[0].excerpts] == ["Page 1", "Page 5"]


def test_pdf_limits_and_errors():
    assert extract(pdf_bytes(True), "pdf").status == "encrypted"
    assert extract(b"%PDF-corrupted", "pdf").status == "invalid"
    assert len(extract(pdf_bytes(), "pdf", Limits(pages=1)).passages) == 1
    assert extract(pdf_bytes(), "pdf", Limits(seconds=0.001)).status == "limit"


def test_docx(folder):
    data = docx_bytes("""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
        <w:r><w:t>Overview</w:t></w:r></w:p>
        <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cloud </w:t></w:r>
        <w:r><w:t>Architecture</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
        </w:body></w:document>""")
    doc = extract(data, "docx")
    assert doc.status == "ok" and doc.passages[0].section == "Heading1"
    assert doc.passages[1].page is None
    (folder / "Example.docx").write_bytes(data)
    refresh(folder, content=True)
    assert content_search("cloud architecture").hits[0].excerpts == [
        ("Paragraph 2", "Cloud Architecture")
    ]
    assert extract(data, "docx", Limits(expanded=20)).status == "limit"


def test_unsupported():
    assert extract(b"", "pptx").status == "unsupported"
    assert extract(b"bad", "docx").status == "invalid"
    assert extract(docx_bytes("<!DOCTYPE x><x/>"), "docx").status == "unsupported"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_plain(encoding):
    text = "# Heading\nಕನ್ನಡ ಸಾಹಿತ್ಯ\n" + "word " * 20000
    assert extract(text.encode(encoding), "text").passages[0].text == text


def test_bad_text():
    assert extract(b"", "text").status == "empty"
    assert extract(b"\xff\xff", "text").status == "invalid"
    assert extract(b"\0hello", "text").status == "invalid"
    assert extract(b"hello", "text", Limits(characters=2)).status == "limit"
    assert extract(b"hello", "text", Limits(size=3)).status == "limit"


def test_image_only_and_empty_pdf_are_distinct():
    from hintleaf.extraction.readers import pdf

    pytest.importorskip("pypdf")
    from pypdf import PdfReader, PdfWriter

    original = PdfReader(BytesIO(pdf_bytes()))
    for number, status in [(1, "image-only"), (2, "empty")]:
        writer = PdfWriter()
        writer.add_page(original.pages[number])
        source = BytesIO()
        writer.write(source)
        doc = pdf(source.getvalue(), Limits())
        assert doc.status == status
        assert not doc.passages[0].text.strip()


def test_worker_cleanup_and_bad_output(monkeypatch):
    import subprocess
    import sys
    from threading import Event

    original = subprocess.Popen
    launched = []
    script = "import time;time.sleep(10)"

    def controlled(command, **kwargs):
        worker = original([sys.executable, "-I", "-c", script], **kwargs)
        launched.append(worker)
        return worker

    monkeypatch.setattr(subprocess, "Popen", controlled)
    assert extract(b"fixture", "docx", Limits(seconds=0.03)).status == "limit"
    stop = Event()
    stop.set()
    with pytest.raises(InterruptedError):
        extract(b"fixture", "pdf", cancel=stop)
    for failure in ["print('invalid response')", "raise RuntimeError"]:
        script = failure
        assert extract(b"fixture", "docx").status == "error"
    for proc in launched:
        assert proc.poll() is not None
        assert proc.stdin.closed and proc.stdout.closed


def test_parser_failure_isolated(folder, monkeypatch):
    from hintleaf.storage import content
    from hintleaf.storage.database import database, location

    (folder / "bad.docx").write_bytes(b"broken")
    (folder / "good.txt").write_text("readable")
    original = content.extract

    def unavailable(data, kind, *args):
        if kind == "docx":
            raise OSError("cannot launch")
        return original(data, kind, *args)

    monkeypatch.setattr(content, "extract", unavailable)
    refresh(folder, content=True)
    assert content_search("readable").total == 1
    with database(location()) as db:
        assert (
            db.execute("SELECT error FROM files WHERE error IS NOT NULL").fetchone()[0]
            == "Document worker unavailable"
        )


def test_docx_text_cap_and_structure():
    from hintleaf.extraction.readers import docx

    data = docx_bytes("""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body><w:p/><w:p><w:r><w:t>alpha</w:t><w:tab/><w:t>beta</w:t>
        </w:r></w:p></w:body></w:document>""")
    assert docx(data, Limits(characters=9)).status == "limit"
    result = docx(data, Limits(characters=10))
    assert result.passages[0].text == "alpha beta"
    assert result.passages[0].paragraph == 2
