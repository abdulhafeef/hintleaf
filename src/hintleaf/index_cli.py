"""Index management commands."""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from threading import Event

from .extraction.models import Limits
from .storage.database import database, has_fts, location
from .storage.indexer import refresh, remove


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add", help="Register a folder and index its metadata")
    add.add_argument("folder")
    add.add_argument(
        "--content", action="store_true", help="Also store extracted text locally"
    )
    actions.add_parser("list", help="List selected folders")
    actions.add_parser("status", help="Show index statistics")
    update = actions.add_parser("refresh", help="Update all registered folders")
    rebuild = actions.add_parser(
        "rebuild", help="Recreate records for registered folders"
    )
    descriptions = {
        "size": "Input bytes",
        "characters": "Extracted characters",
        "expanded": "Expanded DOCX bytes",
        "pages": "PDF pages",
        "seconds": "Worker timeout in seconds",
    }
    for command in (add, update, rebuild):
        for key, default in vars(Limits()).items():
            command.add_argument(
                "--max-" + key,
                type=type(default),
                default=default,
                help=f"{descriptions[key]} (default {default})",
            )
    drop = actions.add_parser(
        "remove", help="Forget a folder without deleting originals"
    )
    drop.add_argument("folder")
    clear = actions.add_parser("clear", help="Forget all folders and indexed data")
    clear.add_argument("--yes", action="store_true", help="Confirm without prompting")


def manage(args: argparse.Namespace, stop: Event) -> int:
    print(f"Local index: {location()}")
    if getattr(args, "folder", None) == "":
        raise ValueError("Directory cannot be empty")
    if args.action in ("add", "refresh", "rebuild"):
        limits = Limits(**{k: getattr(args, "max_" + k) for k in vars(Limits())})
    if args.action == "clear":
        if not args.yes and (
            not sys.stdin.isatty()
            or input("Clear all index records? [y/N] ").lower() != "y"
        ):
            raise ValueError("Clear cancelled. Use --yes to confirm.")
        remove(None)
    elif args.action == "remove":
        remove(Path(args.folder))
    elif args.action == "add":
        mode = "metadata and unencrypted text" if args.content else "metadata only"
        print(f"Indexing {mode} for {args.folder!r}")
        refresh(Path(args.folder), cancel=stop, content=args.content, limits=limits)
    elif args.action in ("refresh", "rebuild"):
        refresh(rebuild=args.action == "rebuild", cancel=stop, limits=limits)
    if args.action in ("clear", "remove"):
        print("Index records removed. Original files unchanged.")
    with database(location()) as db:
        old = db.execute("PRAGMA user_version").fetchone()[0] == 1
        if old:
            print("Run index refresh to migrate v0.2 document structure.")
        tracked = (
            set() if old else {r[0] for r in db.execute("SELECT root FROM tracking")}
        )
        for row in db.execute("SELECT * FROM roots ORDER BY root"):
            mode = "content" if row["content"] else "metadata"
            print(f"{row['root']!r} ({mode})")
            if args.action == "status":
                updated = datetime.fromtimestamp(row["updated"] / 1e9)
                print(
                    "  Last full sync",
                    updated,
                    "History enabled",
                    row["root"] in tracked,
                )
        print("Files:", db.execute("SELECT count(*) FROM files").fetchone()[0])
        if args.action == "status":
            print("SQLite FTS5:", "available" if has_fts(db) else "unavailable")
            print(
                "Shared content versions:",
                db.execute("""SELECT count(*) FROM
                (SELECT document FROM files WHERE document IS NOT NULL
                GROUP BY document HAVING count(*)>1)""").fetchone()[0],
            )
            for row in db.execute("""SELECT status,count(*) FROM passages
                WHERE page IS NOT NULL GROUP BY status ORDER BY status"""):
                print(f"PDF pages ({row[0]}): {row[1]}")
        for row in db.execute("SELECT status,count(*) FROM documents GROUP BY status"):
            print(f"Documents ({row[0]}): {row[1]}")
        for row in db.execute("""SELECT COALESCE(error,warning),count(*) FROM files
              LEFT JOIN documents ON document=id WHERE error IS NOT NULL
              OR warning IS NOT NULL GROUP BY COALESCE(error,warning)"""):
            print(f"Warning: {row[0]} ({row[1]} files)", file=sys.stderr)
    return 0
