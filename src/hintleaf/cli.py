"""Command-line adapter for direct and indexed retrieval."""

import argparse
import signal
import sqlite3
import sys
from importlib.metadata import version
from threading import Event
from time import perf_counter

from . import index_cli
from .core.identity import DuplicateReport, find_duplicates
from .core.scanner import scan
from .search import Results, query_terms, search
from .storage.content import content_search
from .storage.indexer import indexed_search


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hintleaf", description="Offline file and document search"
    )
    parser.add_argument(
        "--version", action="version", version=f"hintleaf {version('hintleaf')}"
    )
    commands = parser.add_subparsers(required=True, dest="command")
    command = commands.add_parser("scan", help="Inspect selected folders recursively")
    command.add_argument("directories", nargs="+")
    command.add_argument(
        "--duplicates",
        action="store_true",
        help="Compare same-size files using SHA-256",
    )
    _filters(command)
    find = commands.add_parser("search", help="Find files by name or folder")
    find.add_argument("query")
    find.add_argument(
        "--root",
        action="append",
        dest="directories",
        default=[],
        help="Scan a folder directly (repeatable). Omit to use the index.",
    )
    find.add_argument(
        "--limit", type=int, default=20, help="Maximum displayed files (default 20)"
    )
    find.add_argument("--explain", action="store_true", help="Show the match reason")
    find.add_argument(
        "--content", action="store_true", help="Search stored document text"
    )
    find.add_argument(
        "--passages", type=int, default=1, help="Excerpts per matching file"
    )
    _filters(find)
    index_cli.configure(commands.add_parser("index", help="Manage local index"))
    return parser


def _filters(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--include-hidden",
        action="store_true",
        help="Include hidden files and directories",
    )
    command.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="Skip matching file or folder names (repeatable)",
    )
    command.add_argument(
        "--ext",
        action="append",
        default=[],
        help="Match an extension, e.g. txt (repeatable)",
    )


def _show_duplicates(report: DuplicateReport) -> None:
    print(f"Files hashed: {report.hashed}")
    for path, aliases in report.aliases.items():
        for alias in aliases:
            print(f"Hard link: {str(alias)!r} shares storage with {str(path)!r}")
    if report.cancelled:
        return
    print(f"Duplicate content groups: {len(report.groups)}")
    for number, paths in enumerate(report.groups.values(), 1):
        print(f"Group {number} ({len(paths)} independent files)")
        for path in sorted(paths):
            print(f"  {str(path)!r}")


def _size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024:
            return f"{value:g} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TiB"


def _show_results(results: Results, explain: bool) -> None:
    for hit in results.hits:
        file = hit.file
        print(f"{file.name!r}  {file.extension or '—'!r}  {_size(file.size)}")
        print(f"  {str(file.path)!r}")
        if explain or hit.excerpts:
            print(f"  {hit.reason}")
        for label, snippet in hit.excerpts:
            print(f"  {label!r}  {snippet!r}")
        if hit.matching_parts > len(hit.excerpts):
            print(f"  Additional matches: {hit.matching_parts - len(hit.excerpts)}")
    print(f"Matches: {results.total} | Displayed: {len(results.hits)}")
    if results.unavailable:
        print(
            f"Stale or unavailable: {results.unavailable}. Refresh the index.",
            file=sys.stderr,
        )


def _run(args: argparse.Namespace, stop: Event) -> int:
    if args.command == "index":
        return index_cli.manage(args, stop)
    if args.command == "search" and not args.directories:
        if args.exclude or args.include_hidden:
            raise ValueError("--exclude and --include-hidden require --root")
        if args.content:
            results = content_search(
                args.query,
                limit=args.limit,
                extensions=args.ext,
                cancel=stop,
                passages=args.passages,
            )
        else:
            results = indexed_search(
                args.query, limit=args.limit, extensions=args.ext, cancel=stop
            )
        _show_results(results, args.explain)
        return 0
    result = scan(
        args.directories,
        include_hidden=args.include_hidden,
        exclude=args.exclude,
        extensions=args.ext,
        cancel=stop,
    )
    if args.command == "search":
        started = perf_counter()
        _show_results(
            search(result.files, args.query, limit=args.limit, cancel=stop),
            args.explain,
        )
        print(f"Search time: {perf_counter() - started:.4f} s")
    duplicates = None
    if args.command == "scan" and args.duplicates and not result.cancelled:
        duplicates = find_duplicates(result.files, stop)
    errors = result.errors + (duplicates.errors if duplicates else [])
    print(f"Directories scanned: {result.directories}")
    print(f"Repeated directory paths skipped: {result.repeated_directories}")
    print(f"Directories skipped: {result.skipped_directories}")
    print(f"Links skipped: {result.skipped_links}")
    print(f"Files discovered: {result.discovered}")
    print(f"Files processed (metadata): {len(result.files)}")
    print(f"Files skipped: {result.skipped_files}")
    if duplicates is not None:
        _show_duplicates(duplicates)
    print(f"Errors: {len(errors)}")
    for error in errors:
        print(
            f"Warning during {error.operation} at {str(error.path)!r}: {error.message}",
            file=sys.stderr,
        )
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if "" in getattr(args, "directories", []):
        parser.error("Directory cannot be empty")
    if args.command == "search":
        if args.content and args.directories:
            parser.error("--content uses indexed folders only. Omit --root.")
        if args.limit < 1 or args.passages < 1:
            parser.error("Limit must be positive")
        try:
            query_terms(args.query)
        except ValueError as exc:
            parser.error(str(exc))
    stop = Event()
    start = perf_counter()
    previous = signal.getsignal(signal.SIGINT)
    if getattr(args, "action", None) != "clear":
        signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        status = _run(args, stop)
    except KeyboardInterrupt:
        stop.set()
        status = 130
    except (OSError, sqlite3.Error, ValueError, EOFError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        status = 1
    finally:
        signal.signal(signal.SIGINT, previous)
    print(f"Total time: {perf_counter() - start:.3f} s")
    if stop.is_set():
        print("Operation cancelled. Counts may be partial.", file=sys.stderr)
        return 130
    return status
