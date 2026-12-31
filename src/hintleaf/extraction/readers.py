"""Format readers. No link resolution, password attempts or attachment parsing."""

from codecs import BOM_UTF16_BE, BOM_UTF16_LE
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from .models import Document, Limits, Passage
from .structure import bookmarks, word_level
from .typography import Layout, apply_candidates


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
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    styles = {}
    with ZipFile(BytesIO(data)) as archive:
        if sum(member.file_size for member in archive.infolist()) > limits.expanded:
            return Document("limit", warning="Archive expansion limit exceeded")
        with archive.open("word/document.xml") as member:
            xml = member.read(limits.expanded + 1).decode("utf-8-sig")
        if "word/styles.xml" in archive.namelist():
            try:
                raw = archive.read("word/styles.xml").decode("utf-8-sig")
                if "<!DOCTYPE" not in raw and "\x00" not in raw:
                    for node in ElementTree.fromstring(raw).iter(w + "style"):
                        title = node.find(w + "name")
                        depth = node.find(f"{w}pPr/{w}outlineLvl")
                        styles[node.get(w + "styleId")] = word_level(
                            title.get(w + "val", "") if title is not None else "",
                            depth.get(w + "val", "") if depth is not None else "",
                        )
            except (UnicodeError, ElementTree.ParseError):
                styles.clear()
    if "<!DOCTYPE" in xml or "\x00" in xml:
        return Document("unsupported", warning="Unsupported document XML")
    tree = ElementTree.fromstring(xml)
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
        depth = p.find(f"{w}pPr/{w}outlineLvl")
        level = styles.get(section, word_level(section or "", ""))
        if depth is not None:
            level = word_level("", depth.get(w + "val", ""))
        passages.append(
            Passage(
                text,
                paragraph=number,
                section=section,
                level=level,
                heading=text if level is not None else None,
            )
        )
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
    outline = bookmarks(reader)
    candidates = {}
    for number, page in enumerate(reader.pages, 1):
        if number > limits.pages:
            return Document("partial", passages, "Page limit reached")
        try:
            layout = Layout()
            text = page.extract_text(visitor_text=layout.visit) or ""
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
        passage = Passage(text, page=number, status=status)
        # Only a single bookmark matching the first nonempty line anchors a page.
        anchors = outline.get(number, [])
        if (
            len(anchors) == 1
            and text.strip()
            and text.strip().splitlines()[0].strip() == anchors[0][1]
        ):
            passage.level, passage.heading = anchors[0]
        if status == "ok" and not anchors:
            try:
                if not page.rotation and page.mediabox.bottom == 0:
                    candidate = layout.candidate(text, float(page.mediabox.height))
                    if candidate:
                        candidates[number] = candidate
            except Exception:
                # Malformed optional geometry cannot invalidate selectable text.
                layout.usable = False
        passages.append(passage)
    apply_candidates(passages, candidates)
    if not passages or all(p.status == "empty" for p in passages):
        return Document("empty", passages)
    if not any(p.text.strip() for p in passages):
        if any(p.status == "error" for p in passages):
            return Document("invalid", passages, "No readable PDF pages")
        return Document("image-only", passages, "No selectable PDF text")
    if any(p.status != "ok" for p in passages):
        return Document("partial", passages, "Some pages have little or no text")
    return Document("ok", passages)
