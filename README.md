# Hintleaf

**Find what you remember. Rediscover what you forgot.**

Hintleaf is an offline personal search project for finding documents even when
their names and locations have slipped your mind.

## Current status

Version 0.1.0 is a command-line foundation for file discovery. It can inventory
selected folders and report likely exact copies. Text search, indexing, previews
and the desktop interface are [planned](docs/roadmap.md).

- Scan multiple folder trees, including Unicode and Kannada paths.
- Exclude hidden entries by default, filter extensions and skip names by glob.
- Avoid repeated directory visits and skip symbolic links.
- Optionally compare same-size files by SHA-256 and identify hard-linked names.
- Continue past filesystem errors and stop with Ctrl+C.

## Local installation

Use Python 3.12 or newer. From the repository root on Linux or macOS, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

On Windows use `py -m venv .venv` and activate with
`.venv\Scripts\Activate.ps1` in PowerShell. Validation so far is on Linux.

With uv, use `uv venv .venv`, activate it, then run
`uv pip install -e '.[dev]'`. For just the CLI, replace `'.[dev]'` with
`.`. The engine uses only the Python standard library.

## Try it

Replace the example directories with folders you want to inspect.

```sh
hintleaf --help
hintleaf --version
hintleaf scan --help
hintleaf scan "sample notes"
hintleaf scan "sample notes" "project archive" --duplicates
hintleaf scan "sample notes" --ext txt --ext md --exclude "draft*" --exclude build
hintleaf scan "sample notes" --include-hidden
```

`python -m hintleaf` accepts the same arguments. Exclusions match individual
file or folder names, case-sensitively. Quote globs to keep the shell from
expanding them. Extensions match the final suffix without regard to case.
Hidden or excluded directories are skipped as units. Filters also apply to
the selected directory name.

The default summary counts metadata records. Use `--duplicates` to print
matching paths. Repeated roots do not add copies. A hard link is another
name for the same underlying file. Matching hashes are evidence of identical
content at scan time. Review the files yourself before acting on the results.

Exit codes are 0 for success, 1 for filesystem errors, 2 for invalid arguments
and 130 for an interrupted scan. An interrupted scan reports partial counts.

## Privacy

Only supply folders you want inspected. A scan includes mounted folders below
those roots, so choose local trees for fully offline operation. Hintleaf has
no telemetry, cloud calls, background scanning or persistent index. The engine
opens documents only for reading during duplicate checks. The OS may update
access times. Duplicate output and warnings can reveal paths in your terminal.

## Development

```sh
python -m pytest
ruff check .
ruff format --check .
```

See [Contributing](CONTRIBUTING.md), [Architecture and benchmarks](docs/architecture.md)
and the [roadmap](docs/roadmap.md). The next milestone is a small, testable
filename and path search over a scan result.
