# Hintleaf

**Find what you remember. Rediscover what you forgot.**

Hintleaf is a local personal search engine. Version 0.3.0 provides a command-line
interface for finding files by remembered words, folder names or document text.
You choose which folders to search and whether to keep an index.

## Installation

Use Python 3.12 or newer. From a fresh checkout on Linux or macOS, run

```sh
uv venv .venv
source .venv/bin/activate
uv pip install -e '.[documents]'
```

With standard Python, use `python3 -m venv .venv` and
`python -m pip install -e '.[documents]'` after activation. Windows users
can run `py -m venv .venv` and `.venv\Scripts\Activate.ps1` in PowerShell.
Linux tests cover Python 3.12, 3.13 and 3.14. Windows and macOS still need
native validation.

- `.` installs the standard-library core including TXT, Markdown and DOCX.
- `'.[documents]'` adds selectable-text PDF support via pypdf.
- `'.[dev,documents]'` includes pytest, Ruff and coverage for development.

Document searches require SQLite FTS5. Filename search works without it.

## Search without saving anything

Replace the example paths with folders you choose. Use `python -m hintleaf`
or the installed `hintleaf` command.

```sh
hintleaf --version
hintleaf scan "sample notes"
hintleaf scan "sample notes" "archive" --duplicates
hintleaf search "cloud mod 4" --root "sample notes" --explain
hintleaf search "AI notes" --root "sample notes" --root "archive" --ext pdf
hintleaf search "ಕನ್ನಡ" --root "sample notes" --limit 10
```

Scan and direct search skip hidden entries and symbolic links by default.
Use `--include-hidden`, repeatable `--exclude 'draft*'` or `--ext md` to adjust
selection. Exclusions match individual names case-sensitively, including
selected folder names. Duplicate reports distinguish repeated directories,
hard links and independent same-size files with matching SHA-256 fingerprints.
No original is edited or removed.

## Save an index for repeated searches

```sh
hintleaf index add "archive"
hintleaf search "project notes"
hintleaf index add "sample notes" --content
hintleaf search "Google File System" --content --ext pdf --passages 3
hintleaf index status
hintleaf index refresh
hintleaf index remove "sample notes"
```

An ordinary `index add` stores metadata only and revokes any prior content
permission for that root. Adding a folder with
`--content` also stores extracted text. A search without `--root` uses the
saved index. Run `index refresh` after edits, moves or deletions. Content
queries verify sources on disk, so broad searches can take longer.
`index clear` asks before forgetting all indexed data. It leaves originals intact.

## Search by section and follow changes

For an existing 0.2 index, run `hintleaf index refresh` to upgrade it first.
Use a content-enabled folder for heading or document queries.

```sh
hintleaf search "Google File System" --scope heading --highlight
hintleaf search "ಕನ್ನಡ AI" --scope combined --json
hintleaf search "cloud architecture" --scope document --passages 2
hintleaf watch --once
hintleaf watch --interval 5
```

The foreground watcher uses Linux notifications on supported local filesystems
and falls back to polling. Use `watch --poll` to force polling. Ctrl+C stops
monitoring. No service is installed. `index status` shows last full sync times.
To remember missing paths after refresh, opt in with
`hintleaf history enable "sample notes"` before files disappear. Review
`hintleaf history missing` or explicitly request `hintleaf history trash`
on Linux. See [privacy and retention](docs/privacy.md) before enabling history.

## Privacy and limits

There is no telemetry, startup service or cloud processing. Choose local
folders carefully because mounted subfolders are included. The index is
**unencrypted**. Linux defaults to `$XDG_DATA_HOME/hintleaf/index.sqlite3`
or `~/.local/share/hintleaf/index.sqlite3`. Set `HINTLEAF_INDEX` to a dedicated
file in a private directory to use another location. Removing records does not guarantee secure erasure.
Search output can contain private paths and excerpts. Reading files may update
OS access times.

See [search](docs/search.md), [indexing and recovery](docs/indexing.md),
[format limits](docs/document-extraction.md), [architecture](docs/architecture.md)
and [measurements](docs/benchmarks.md). OCR, the desktop
interface and semantic retrieval remain on the [roadmap](docs/roadmap.md).

## Development

```sh
uv pip install -e '.[dev,documents]'
python -m pytest
ruff check .
ruff format --check .
```

See [Contributing](CONTRIBUTING.md) for synthetic fixture and benchmark guidance.
