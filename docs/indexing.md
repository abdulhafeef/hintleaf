# Index ownership and recovery

## Commands

| Command after `hintleaf index` | Effect |
| --- | --- |
| `add "folder"` | Add or refresh that root with metadata only |
| `add "folder" --content` | Also store supported document text |
| `list` or `status` | Show database path, root modes, counts and warnings |
| `refresh` | Reconcile all registered roots manually |
| `rebuild` | Recreate file records and re-extract content in a transaction |
| `remove "folder"` | Forget that root and prune unreferenced records |
| `clear` | Confirm interactively before forgetting all roots |
| `clear --yes` | Explicit non-interactive confirmation |

Adding a content root again without `--content` revokes that root's text
permission. A path under another enabled root stays authorized. An identical
copy elsewhere receives no permission through its hash or inode. Only roots
that include a path grant access. Hidden entries and links are skipped during
indexing. The scanner can cross mount boundaries.

## Location and privacy

Linux uses the absolute XDG data directory or `~/.local/share`, macOS uses
`~/Library/Application Support`, and Windows uses LocalAppData. Each contains
`hintleaf/index.sqlite3`. Override the entire file path with `HINTLEAF_INDEX`.
Use a private directory outside source control. Newly created app directories
and databases request Unix modes 0700 and 0600 respectively. Existing directory
permissions are unchanged. On POSIX, an index owned by someone else or with
group or other access is rejected. Use a directory only you can modify.
Reserve the database name and its sidecars. SQLite may create rollback
journals, WAL or shared-memory files. Linked sidecars are rejected. Indexing
skips the database and names beginning with its full path followed by a hyphen.
When removing an unavailable root, supply its stored absolute path from
`index list`. Removal does not follow a newly redirected folder.

SQLite contains absolute paths, normalized search keys, sizes, timestamps and
available filesystem identifiers. Opted-in locations may also store SHA-256,
original text, search tokens, page or paragraph references and parser status.
Ordinary SQLite provides no encryption. Deleted data can survive in free pages,
journals, filesystem snapshots or backups. Clear and remove affect only stored
records. When the final authorized location disappears, a trigger removes the
passage from FTS5 search results. SQLite may retain older token segments or
text on disk. Neither command promises secure erasure.

## Consistency

Each update holds one SQLite write transaction. A missing or replaced root,
scan error, cancellation or failed write aborts the update. Other readers
see committed state. A refresh enumerates the selected trees again and only
changes file rows whose size, modification time, status time or identity
changed. A move is reconciled as removal and addition. Hard-linked names have
separate paths. Content versions can be reused by digest and parser.

On Windows, path change time can reflect creation time. Full refresh reads
eligible content-enabled documents again to check their digests, even if
metadata matches. Unchanged digests reuse extracted passages. This costs
additional I/O on Windows, including periodic reconciliation.

An unchanged metadata snapshot can miss an edit on filesystems with coarse or
restored timestamps. Content search rehashes candidates and skips mismatches.
Use rebuild to force new extraction. Indexed results are checked against current
paths, permissions and registered roots. This is a best-effort live check.
Concurrent writers can still make results stale.

### Nested storage

A mount can disappear while the folder underneath it remains readable.
Before updating and again before commit, Hintleaf checks the parent directories
of previously indexed files whose recorded device differs from the root.
If a parent was deleted, its nearest surviving ancestor must still be on that
device. A mismatch, failed access or redirection aborts the transaction,
including a rebuild. Reconnect the volume and retry. If you intentionally
retired it, remove the affected registered root and register the desired
folders again. Removal forgets the root's records.

This guard depends on stable device and inode information. Same-device bind
mounts, filesystems without usable identities, reused device numbers and
disconnects followed by reconnection between checks can escape detection.
An accessible but empty network filesystem can also resemble normal deletion.
Register removable volumes separately whenever possible.

If an update fails, resolve permission, space or mount issues and retry.
Close competing writers if SQLite reports a lock. Preserve a damaged database
and its sidecars together before attempting recovery. Select a fresh private
`HINTLEAF_INDEX` and register folders again. The program rejects unknown schema
versions and never automatically replaces an existing database.

In a synthetic clear test with SQLite 3.54.1, rollback journal mode DELETE
and `PRAGMA secure_delete=1`, the FTS query returned zero rows after clear.
The original test token was still present in the database bytes. Treat
the database, its sidecars and any backups as sensitive even after clearing.

## Upgrading a 0.2 index

Existing name and literal searches can read schema 1. The first write upgrades
it to schema 2 in the same immediate transaction as the operation. Run
`hintleaf index refresh` with the documents extra installed. It adds passage
heading and level fields, optional tracking and history tables and preserves
root membership and content choices. During refresh, eligible legacy PDF and
DOCX versions are read again for structure. Failed worker launches keep their
previous cached version subject to live verification. Unchanged text versions
need no extraction. A failed transaction rolls back both DDL and updates.
Unknown versions are rejected. Older clients cannot use the upgraded file.
Keep a private backup with all clients closed before upgrading important data.

## Foreground synchronization

Run `hintleaf watch` to reconcile offline changes and follow registered roots
until Ctrl+C. `--once` does one stable refresh with up to three attempts.
`index status` reports full synchronization times. An incremental write
leaves the last full scan time unchanged.

- `--interval 5` sets seconds between root checks or fallback polls.
- `--period 300` schedules a full reconciliation even without notifications.
- `--settle 0.5` separates stability samples. Times must be positive and
  at most one day.
- `--poll` forces polling. Use this for remote or unusual mount setups.

On Linux, [inotify](https://man7.org/linux/man-pages/man7/inotify.7.html)
watches each visited directory before enumeration. Native mode is limited
to recognized ext2–4, XFS, Btrfs, tmpfs and F2FS devices. A failed watch,
an unknown device, over 8,192 watched folders, or an index inside a root
switches the collection to polling. Windows and macOS use polling.
[Watchdog](https://pypi.org/project/watchdog/) offers additional backends.
The small Linux adapter uses libc through ctypes to avoid a dependency and
observer threads. It reuses the existing scanner and transactions.

A notification wakes the loop. Up to two 64 KiB batches can identify one
ordinary write. An existing unaliased file must still match the stored
device and inode, have valid root membership, remain accessible and give
stable metadata. The transaction checks authorization again and releases
unreferenced old text. A creation, rename, ambiguous event, lost watch or
queue overflow triggers full reconciliation and a fresh watch set. Bursts
coalesce without retaining a user-space event backlog. Storage errors and
database locks back off up to 60 seconds. Racing samples get shorter retries.

Polls cost O(files + directories) time and O(files) memory. Idle native
operation retains a directory map and checks registrations. Hard-link edits
outside watched directories, memory-mapped writes, mount changes or lost
events can wait until the periodic refresh. A continuously changing tree or
unavailable root can delay full updates. Two equal samples cannot guarantee a
writer has finished. Transient files may disappear between samples.
Temporary names matching `*.tmp`, `*.part`,
`*.crdownload`, `*.download`, `~$*` and `*~` are excluded from indexing
even during manual updates. Matching is case-sensitive. A watcher uses
default extraction limits. Stop it before a manual operation if locks persist.
