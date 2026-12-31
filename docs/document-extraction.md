# Opt-in document retrieval

Use `hintleaf index add "folder" --content`. Unsupported formats remain
searchable by filename. Text processing is local and read-only. The database
stores a SHA-256 document key, format-specific extractor revision, status,
warning and passages. Extraction is shared only for matching bytes and
compatible readers.

| Format | Indexed unit | Limitations |
| --- | --- | --- |
| TXT, MD, Markdown | Whole text including structural markers | UTF-8 with optional BOM or BOM-identified UTF-16. Invalid encodings and binary controls are rejected. |
| PDF | One passage per physical page, counted from 1 | Requires the documents extra. Selectable text only. Encrypted documents are skipped. |
| DOCX | Nonempty body paragraphs, including table cells in XML order | Paragraph numbers count empty paragraphs too. Style identifiers can identify headings. There are no invented page numbers. |

PDF pages can be ok, empty, limited (under 12 stripped characters), image-only
or errored. A mix of usable and limited pages gives a partial document.
At normal completion, a PDF with only blank pages is empty. If no page has
text, detected images yield image-only status and page errors yield invalid
status. Rebuild older indexes to apply revised classifications to cached PDFs.
Image detection checks direct image objects on pages without selectable text.
Nested or inline images may be missed. Extracted order depends on the PDF's
layout and fonts. No OCR, rendering or password recovery is attempted.

The DOCX reader opens only the main UTF-8 WordprocessingML part, rejects
document type declarations and reads text runs, tabs and breaks. It does
not fetch external relationships or run macros. Headers, footers, footnotes,
text boxes, revisions, drawing order and complex tables lack dedicated support.

## Bounds

Override these on `index add`, `index refresh` or `index rebuild`. They apply
to new extraction work. Rebuild to reprocess cached versions with new limits.

| Option | Default |
| --- | ---: |
| `--max-size` | 16,777,216 input bytes |
| `--max-characters` | 1,000,000 extracted characters |
| `--max-pages` | 300 PDF pages |
| `--max-expanded` | 33,554,432 declared uncompressed DOCX bytes |
| `--max-seconds` | 15 seconds per PDF or DOCX worker |

A PDF may return only earlier pages when a cap is reached. Oversized text
or DOCX is skipped. Linux workers also request a 512 MiB virtual address
space limit. Other platforms lack that memory guard. A subprocess bounds
parser lifetime but provides no security sandbox. Malformed or unusually
compressed documents can still consume resources. Keep the parser updated.

[PyPDF](https://pypi.org/project/pypdf/) is an optional pure Python PDF
reader under BSD-3-Clause. The standard library covers the narrow DOCX
subset, avoiding a separate Word object model and XML extension dependency.
Project licensing remains undecided.

Search uses normalized tokens and retains original offsets. Each excerpt
includes the match with about 85 characters of context on either side,
trimmed toward whitespace to reduce broken combining sequences. This is
a heuristic. There is no full Unicode grapheme segmentation or cross-page
phrase joining.
