# Hintleaf 0.1 architecture

The data flow is `CLI → scan → ScanResult → optional find_duplicates → DuplicateReport`.
The engine has no terminal, storage or network dependency. A future interface
can pass the same folder selection and cancellation event to a worker and
display its result. All state lasts for one invocation.

## Components

| File in src/hintleaf | Responsibility |
| --- | --- |
| __init__.py and core/__init__.py | Mark package boundaries without startup work |
| __main__.py | Delegate module execution to the CLI |
| cli.py | Parse options, handle Ctrl+C, time work, render results and set exit status |
| core/models.py | Define immutable file snapshots and errors, plus mutable scan totals |
| core/scanner.py | Traverse roots, filter entries and collect metadata |
| core/identity.py | Check snapshots, hash candidates and separate aliases from copies |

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
checked again before reporting a matching group. Digests are transient
report keys. A new scan recomputes results after edits, moves or deletions.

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

## Synthetic benchmark

On Linux with the development environment active, run

```sh
for count in 100 1000 10000; do python benchmarks/scan.py "$count"; done
```

Each fresh process creates 100 eight-byte files per child directory. Each
distinct value occurs twice, so every file requires hashing. Timings use
perf_counter and exclude fixture creation, terminal output and cleanup.
Peak resident memory uses Linux ru_maxrss and includes interpreter, setup,
metadata and duplicate processing. The script checks counts and errors.

| Files | Directories | Pairs | Scan (s) | Comparison (s) | Peak RSS (MiB) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 2 | 50 | 0.0016 | 0.0060 | 19.61 |
| 1,000 | 11 | 500 | 0.0272 | 0.0764 | 20.76 |
| 10,000 | 101 | 5,000 | 0.2026 | 0.6798 | 31.70 |

One run per size on Linux x86-64, Intel Core i3-7100U, about 8 GB RAM,
CPython 3.14.10. Recently written files can benefit from OS caching.
These timings measure small-file overhead. Large media, slow drives and
cold caches can produce very different results.
