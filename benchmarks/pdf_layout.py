"""Labelled synthetic PDF headings and visually plausible distractors."""

from io import BytesIO

from hintleaf.extraction import extract

# Visible first line, points, bold, expected heading.
PAGES = [
    ("1 Distributed Storage", 18, False, True),
    ("1.1 Replica Placement", 15, True, True),
    ("Resource Allocation", 16, True, True),
    ("Data Compression", 18, False, True),
    ("4.2 Election Algorithms", 14, False, True),
    ("Compiler Construction", 12, True, True),
    ("Sequence Alignment", 20, True, True),
    ("2.1 Virtual Memory", 16, False, True),
    ("Page 27", 18, True, False),
    ("Figure 5 Process diagram", 16, True, False),
    ("Table 3 Measurements", 16, True, False),
    ("Energy = mass x velocity", 20, True, False),
    ("These measurements are preliminary.", 17, True, False),
    ("Running Course Title", 19, True, False),
    ("Running Course Title", 19, True, False),
    ("Sorting Algorithms ........ 34", 17, True, False),
    ("Units   Price   Amount", 16, True, False),
    ("Table of Contents", 17, True, False),
    ("Some emphasized words", 11, True, False),
    ("2026", 24, True, False),
]


def fixture(outlines: bool) -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    fonts = DictionaryObject()
    for key, face in (("/R", "/Helvetica"), ("/B", "/Helvetica-Bold")):
        fonts[NameObject(key)] = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject(face),
            }
        )
    for n, (label, size, bold, positive) in enumerate(PAGES):
        page = writer.add_blank_page(600, 800)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        lines = [
            (label, size, bold, 680),
            ("Each unit contains original notes.", 11, False, 640),
            ("These are examples for class.", 11, False, 624),
            ("End of the current passage.", 11, False, 608),
            (str(n + 1), 10, False, 28),
        ]
        if not outlines:
            lines.insert(0, ("School of Computing", 15, True, 778))
        stream = DecodedStreamObject()
        stream.set_data(
            "\n".join(
                f"BT /{'B' if heavy else 'R'} {pt} Tf 56 {y} Td ({text}) Tj ET"
                for text, pt, heavy, y in lines
            ).encode()
        )
        page[NameObject("/Contents")] = stream
        if outlines and positive:
            writer.add_outline_item(label, n)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


if __name__ == "__main__":
    truth = {(i, label) for i, (label, _, _, ok) in enumerate(PAGES, 1) if ok}
    for explicit in (False, True):
        doc = extract(fixture(explicit), "pdf")
        assert len(doc.passages) == len(PAGES)
        actual = {(p.page, p.heading) for p in doc.passages if p.heading}
        hits = len(actual & truth)
        print(
            "outlines", explicit, "TP", hits, "FP", actual - truth, "FN", truth - actual
        )
