# Hintleaf 0.3 architecture

The CLI owns arguments, presentation, exit codes and Ctrl+C. It calls the same
engine functions a desktop worker can use. Direct queries pass scanner records
to search. Persistent queries stream SQLite candidates through the same ranker.
Index and history management and the foreground watcher can write to the database.

## Components

| File in src/hintleaf | Responsibility |
| --- | --- |
| `__init__.py` and `core/__init__.py` | Mark package boundaries without startup work |
| `__main__.py` | Delegate module execution to the CLI |
| cli.py | Parse options, handle Ctrl+C, time work, render results and set exit status |
| core/models.py | Define immutable file snapshots and errors, plus mutable scan totals |
| core/scanner.py | Traverse roots, filter entries and collect metadata |
| core/identity.py | Check snapshots, hash candidates and separate aliases from copies |
| search.py | Token offsets, metadata ranking and bounded retrieval |
| index_cli.py | Index command arguments and summaries |
| storage/database.py | Platform paths, schema, transactions and FTS5 detection |
| storage/indexer.py | Full reconciliation, isolated edits, pruning and indexed name search |
| storage/sources.py | Restore FileInfo records and check access and root identity |
| storage/content.py | Content version reuse, FTS5 queries and original excerpts |
| storage/ranked.py | FTS candidate grouping, section context, proximity and evidence ranking |
| extraction/structure.py | Markdown and text blocks, outline and style evidence |
| sync.py | Stable snapshot checks, native and polling synchronization, retries |
| notifications.py | Bounded Linux inotify invalidation and local filesystem selection |
| extraction/typography.py | Conservative PDF heading evidence inside the existing worker |
| storage/history.py | Optional retention, reconciliation and live availability checks |
| storage/trash.py | Targeted FreeDesktop metadata and payload identity checks |
| extraction/models.py | Document, passage and resource limits |
| extraction/readers.py | Text, PDF and Word readers |
| extraction/worker.py | Isolated container parsing |
| `extraction/__init__.py` | Format dispatch and timeout management |

The installed version comes from pyproject.toml through importlib.metadata.
An editable install lets tests exercise the package through its normal imports.

## Traversal

1. Put explicitly selected absolute paths on a stack. Pop one directory at
   a time. This depth-first traversal uses no recursive Python calls.
2. Inspect the directory without following its final link. Skip links, Windows
   reparse points, hidden names and excluded basenames. Hidden means a leading
   dot or the Windows hidden attribute.
3. Remember each opened directory's device and inode, falling back to a
   resolved path where the inode is unavailable. Selecting a child before
   its parent or selecting a root twice still visits its contents once.
4. Iterate one directory with os.scandir. Queue subdirectories, skip links,
   and collect a FileInfo for each accepted regular file. The context manager
   closes the directory before the next one opens. No file bytes are needed.
5. Check a threading.Event between entries and directories. A blocked OS call
   must return before cancellation can take effect.

Discovered files equal successful metadata records plus skipped file entries.
Skipped entries include filtered files, special files and entries whose type
could not be read. Links and skipped directories have separate counters.
Children of pruned directories are unknown. Directory counts reflect successful
opens. A directory read can subsequently fail. Hash errors are separate from
metadata success.

## Location, identity and content

A Path supplies the name, last suffix and parent without storing them twice.
FileInfo also stores byte length, nanosecond modification and status timestamps,
and a device/inode pair when available. The filesystem determines actual clock
precision and the meaning of ctime (metadata change on Unix, historically
creation on Windows). An inode can survive a rename and can be reused after
deletion. These values describe one scan, not a permanent document ID.

The duplicate pass groups by byte length. A unique length cannot match any
other file. Within a size bucket, paths sharing an identity are hard-link
aliases. One representative per identity is enough. Without usable identities
each distinct path must be treated as independent.

When at least two independent candidates remain, fingerprint reads each
representative in 1 MiB chunks, including the zero-byte case. It compares the
snapshot with both the pathname and open descriptor before and after reading.
Matching SHA-256 digests group copies regardless of name. Candidates are
checked again before reporting a matching group. Scan digests are transient
report keys. Opt-in text indexing stores its own digests. A new scan
recomputes results after edits, moves or deletions.

## Failure boundaries

Expected filesystem exceptions become path, operation and message records.
The CLI writes warnings to stderr and continues with other entries.
Unexpected exceptions propagate. Cancellation discards partial duplicate
groups. The engine never deletes or rewrites documents.

This is a best-effort view of a changing tree. Metadata checks cannot detect
every concurrent change or guarantee a transactional snapshot. Parent
components of user-supplied paths may resolve through links. Do not treat
traversal as a sandbox against malicious path replacement. Mounted subtrees
are included. Hash matches are not followed by byte-by-byte verification.
Hard links, timestamps and hidden attributes need testing on more filesystems.

## Cost

For N entries, fixed filters and bounded path lengths, traversal takes
expected O(N) time. Matching more patterns adds work per entry. Metadata,
visited directories, queued paths and errors use O(N) space. Comparison takes
expected O(F + B) time for F accepted files and B candidate bytes read.
Grouping uses O(F) references plus bounded read buffers. Sorting paths for
display costs up to O(F log F). Large collections will eventually need
streaming or batched storage. Single-threaded reads keep disk pressure low.

## Persistent retrieval

SQLite schema version 2 uses an application identifier, foreign keys and
per-operation connections. The relationships are

```text
roots 1 ── optional tracking ── many history
roots 1 ── many membership many ── 1 files
files many ── 0 or 1 documents
documents 1 ── many passages
passages.id ── terms.rowid (FTS5 for nonempty text)
```

A path is unique. The folded path is only a filter. Physical identity is
stored independently of content on each path snapshot. Files can share
a document by digest and extractor version without sharing permissions.
A changed path loses its old document link before extraction. An update
prunes unreferenced rows and a deletion trigger removes FTS entries.

Name search checks at most four mandatory substrings in SQLite before
applying the full [ranking rules](search.md) in Python. This avoids SQLite
LIKE case handling. With bounded names and term counts both routes remain
linear in the number of files. Selecting K results from M matches costs up
to O(M log K) and O(K) space plus a bounded folder token cache. Indexed
search checks only matching paths on disk. A refresh still enumerates each
registered root, including overlap, and uses indexed SQL lookups per path.

Text indexing reads changed supported candidates, hashes bounded bytes and
reuses matching versions. Memory includes one root scan, current document,
normalized tokens, SQLite working memory and one optional parser worker.
FTS query cost depends on posting lists, passage ordering and candidate count.
Source verification adds linear work in the matching bytes. Within a single
matching document, identifiers, size, mtime and ctime permit hard-link digest
reuse for that query. Every path is still opened and checked independently. Even matches past
the display limit are checked for accurate counts. A common word across large
PDFs can therefore be expensive.

See [index management](indexing.md), [document extraction](document-extraction.md)
and [measurements](benchmarks.md).
