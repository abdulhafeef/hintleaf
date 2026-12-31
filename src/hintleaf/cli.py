"""Command-line adapter for Hintleaf's in-memory engine."""

import argparse
import signal
import sys
from importlib.metadata import version
from threading import Event
from time import perf_counter

from .core.identity import DuplicateReport, find_duplicates
from .core.scanner import scan


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hintleaf", description="Offline file discovery"
    )
    parser.add_argument(
        "--version", action="version", version=f"hintleaf {version('hintleaf')}"
    )
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("scan", help="Inspect selected folders recursively")
    command.add_argument("directories", nargs="+")
    command.add_argument(
        "--duplicates",
        action="store_true",
        help="Compare same-size files using SHA-256",
    )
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
    return parser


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


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if "" in args.directories:
        parser.error("Directory cannot be empty")
    stop = Event()
    start = perf_counter()
    previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        result = scan(
            args.directories,
            include_hidden=args.include_hidden,
            exclude=args.exclude,
            extensions=args.ext,
            cancel=stop,
        )
        duplicates = None
        if args.duplicates and not result.cancelled:
            duplicates = find_duplicates(result.files, stop)
    finally:
        signal.signal(signal.SIGINT, previous)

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
    print(f"Total time: {perf_counter() - start:.3f} s")
    if stop.is_set():
        print("Scan cancelled. Counts are partial.", file=sys.stderr)
        return 130
    return 1 if errors else 0
