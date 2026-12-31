"""Format readers. No link resolution, password attempts or attachment parsing."""

from codecs import BOM_UTF16_BE, BOM_UTF16_LE
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from .models import Document, Limits, Passage


def plaintext(data: bytes, limits: Limits) -> Document:
    encoding = (
        "utf-16" if data.startswith((BOM_UTF16_LE, BOM_UTF16_BE)) else "utf-8-sig"
    )
    try:
        text = data.decode(encoding)
    except UnicodeError:
        return Document("invalid", warning="Unsupported or damaged text encoding")
    if any(ord(c) < 32 and c not in "\t\r\n\f" for c in text):
        return Document("invalid", warning="Binary control characters")
    if len(text) > limits.characters:
        return Document("limit", warning="Text limit exceeded")
    if not text.strip():
        return Document("empty")
    return Document("ok", [Passage(text)])


def docx(data: bytes, limits: Limits) -> Document:
    with ZipFile(BytesIO(data)) as archive:
        if sum(member.file_size for member in archive.infolist()) > limits.expanded:
            return Document("limit", warning="Archive expansion limit exceeded")
        with archive.open("word/document.xml") as member:
            xml = member.read(limits.expanded + 1).decode("utf-8-sig")
    if "<!DOCTYPE" in xml or "\x00" in xml:
        return Document("unsupported", warning="Unsupported document XML")
    tree = ElementTree.fromstring(xml)
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    if tree.tag != w + "document":
        return Document("unsupported", warning="Unsupported WordprocessingML")
    passages = []
    length = 0
    for number, p in enumerate(tree.iter(w + "p"), 1):
        parts = []
        for node in p.iter():
            if node.tag == w + "t":
                parts.append(node.text or "")
            elif node.tag in (w + "tab", w + "br", w + "cr"):
                parts.append(" ")
        text = "".join(parts)
        if not text.strip():
            continue
        length += len(text)
        if length > limits.characters or number > 20000:
            return Document("limit", warning="Paragraph or text limit exceeded")
        style = p.find(f"{w}pPr/{w}pStyle")
        section = style.get(w + "val", "")[:100] if style is not None else None
        passages.append(Passage(text, paragraph=number, section=section))
    return Document("ok" if passages else "empty", passages)


def pdf(data: bytes, limits: Limits) -> Document:
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        return Document("invalid", warning="Missing PDF header")
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        return Document("encrypted", warning="Password-protected PDF skipped")
    passages = []
    length = 0
    for number, page in enumerate(reader.pages, 1):
        if number > limits.pages:
            return Document("partial", passages, "Page limit reached")
        try:
            text = page.extract_text() or ""
            status = "ok"
            if not text.strip():
                resources = page.get("/Resources", {})
                objects = (
                    resources.get_object().get("/XObject", {}) if resources else {}
                )
                images = objects and any(
                    obj.get_object().get("/Subtype") == "/Image"
                    for obj in objects.get_object().values()
                )
                status = "image-only" if images else "empty"
            elif len(text.strip()) < 12:
                status = "limited"
        except Exception:
            # Third-party parsing failures are confined to this page.
            text, status = "", "error"
        length += len(text)
        if length > limits.characters:
            return Document("partial", passages, "Text limit reached")
        passages.append(Passage(text, page=number, status=status))
    if not passages or all(p.status == "empty" for p in passages):
        return Document("empty", passages)
    if not any(p.text.strip() for p in passages):
        if any(p.status == "error" for p in passages):
            return Document("invalid", passages, "No readable PDF pages")
        return Document("image-only", passages, "No selectable PDF text")
    if any(p.status != "ok" for p in passages):
        return Document("partial", passages, "Some pages have little or no text")
    return Document("ok", passages)
