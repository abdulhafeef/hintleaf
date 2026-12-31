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
