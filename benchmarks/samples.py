"""Small deterministic, offline fixtures for the retrieval audit."""

from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


def docx(paragraphs: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{namespace}"><w:body>{body}</w:body></w:document>',
        )
    return output.getvalue()


def pdf(pages: list[str | None]) -> bytes:
    """ASCII fixture lines. None denotes an image, empty string a blank page."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(600, 800)
        if text == "":
            continue
        stream = DecodedStreamObject()
        if text is None:
            key, name = "/XObject", "/Picture"
            obj = DecodedStreamObject()
            obj.set_data(b"\x80")
            obj.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                    NameObject("/Width"): NumberObject(1),
                    NameObject("/Height"): NumberObject(1),
                }
            )
            stream.set_data(b"q 100 0 0 100 0 0 cm /Picture Do Q")
        else:
            key, name = "/Font", "/F1"
            obj = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            lines = " ".join(f"({line}) Tj T*" for line in text.splitlines())
            stream.set_data(f"BT /F1 10 Tf 14 TL 20 750 Td {lines} ET".encode("ascii"))
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject(key): DictionaryObject({NameObject(name): obj})}
        )
        page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
