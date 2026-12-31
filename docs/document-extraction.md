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

The DOCX reader reads the main UTF-8 WordprocessingML and optional styles parts, rejects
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

## Structure in 0.3

TXT and Markdown share stored text. Ranked retrieval reconstructs blocks for
the actual extension so identical bytes in different formats can have
different headings. One-based source lines and blank lines delimit body
paragraphs. Markdown recognizes ATX and single-line Setext headings and ignores
heading syntax in backtick and tilde fences. This is a subset of Markdown,
without full handling of nested lists, HTML or multiline Setext blocks.
TXT treats only isolated short multiword uppercase lines without terminal
sentence punctuation as heuristic headings. This misses scripts without case.
Their text is still searchable.

DOCX uses Title, Heading 1–9, style names and outline levels, with explicit
paragraph levels taking priority. Unrecognized styles retain paragraph
references. Inherited styles and core-property titles are not resolved.

PDF uses the existing pypdf worker. A single bookmark matching the first
nonempty page line supplies an explicit outline heading. On unbookmarked
pages the reader also collects
[visitor text](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)
for up to 60 fragments per page. It looks for a short page-opening line
at least 1.25 times the modal body size, separated from at least three
aligned body lines and supported by numbering or bold face. Numbering
suggests depth. Repeated candidates, margins, captions, obvious equations,
contents entries and uncertain transforms suppress inference.

The result distinguishes `pdf outline heading` and `inferred pdf heading`.
An inferred boundary can be wrong. The reader recognizes at most one
heading per page and misses many multi-column, split-run and mid-page
headings. Ordinary selectable text and physical page references remain.
Incomplete extraction can omit inferred headings. Use `index refresh`
with the documents extra to upgrade existing PDF versions to `pdf-3`.
No new parser or licensing requirement is introduced.
