# Missing paths, consent and Trash

All features run locally. Index storage is unencrypted. See
[index ownership](indexing.md) for storage permissions and device limitations.

```sh
hintleaf history enable "sample notes"
hintleaf index refresh
hintleaf history missing --limit 20
hintleaf history trash --json
hintleaf history clear
hintleaf history disable "sample notes"
```

Use the registered folder path shown by `index list`. By default refresh
forgets disappeared paths. Before refresh, `history missing` can also check
current index records. Enabling retention stores the previous path, root,
device and inode where available, size, modification time and last root
update time when a completed scan loses a path. No excerpt, digest or
document bytes are copied to history. When the last authorized path is gone,
refresh prunes searchable text. Until refresh, live validation suppresses
stale content.

- Missing means the path is absent under an accessible parent and verified
  root. It could have moved. No permanent deletion is inferred.
- Storage unavailable includes missing parents or changed devices. Permission
  failures and unverified replacements are reported separately where possible.
- Reappearance at the path or a surviving matching device, inode, size and
  mtime suppresses history on refresh. This can hide an unlinked alias. It
  does not prove a rename. Active search hits have available status.
- Retention has no time expiry. Clear forgets retained rows while preserving
  opt-ins. Disable or remove cascades that root's history. Independently
  enabled overlapping roots keep their own records. Index clear removes all.
  SQLite pages, FTS segments, journals and backups can retain old bytes.
  None of these operations guarantees secure physical erasure.

## Targeted Linux check

Only `history trash` probes Trash metadata. It checks retained missing paths
against the [FreeDesktop Trash specification](https://specifications.freedesktop.org/trash/latest/).
It probes only the same basename in the XDG user Trash and eligible mount
top directories (`.Trash-$uid` and sticky `.Trash/$uid`). It checks directory
ownership, redirects, item identity, size, mtime and a bounded regular
`.trashinfo` file. The decoded original path must agree and its local
deletion timestamp must be plausible since the last update. Nothing enumerates
the Trash collection or reads file bodies during the check. Ordinary scans
skip recognized Trash directories.

A match displays the recorded local timestamp. Use the file manager's Trash
view to inspect recovery options. Hintleaf never restores or deletes files.
Renamed collisions, cross-device copies, entire deleted directories, missing
parents, clock changes, aliases and unsupported metadata may prevent matches.
Filesystem evidence cannot rule out deliberate forgery or inode reuse.
The adapter does not expose payload paths. Windows and macOS return an
unsupported diagnostic. Neither the Windows
[Recycle Bin summary API](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shqueryrecyclebinw)
nor a macOS [Trash directory URL](https://developer.apple.com/documentation/foundation/filemanager/searchpathdirectory/trashdirectory)
alone establishes a trustworthy original location for an individual item.

Conflicting or repeated path and timestamp fields, ambiguous local clock
times and detected metadata changes suppress confirmation. The original
path must still be missing after checking the Trash entry. These checks
cannot make filesystem reads atomic. A replacement at the old path or an
ambiguous collision can leave no confirmed result.
