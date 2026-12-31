# Finding files

`hintleaf search "cloud mod 4" --root "sample" --explain` scans only selected
roots. Repeat `--root` for more folders. Omit it to use indexed metadata.
`--ext` accepts a final suffix with or without a dot, ignores case and is
repeatable. The default result limit is 20. Counts include all current matches.

## Name matching

The engine case-folds text and normalizes to NFC while retaining original paths.
Punctuation such as spaces, periods, quotes, hyphens and underscores separates
terms. Combining marks, joiners, plus signs and number signs remain part of
tokens. No stop words are discarded. Queries accept 1–64 terms within 512
characters. Every term must match somewhere in the name or absolute folder path.
Repeated instances of a term require corresponding token occurrences.

Terms of one or two characters, numbers and terms containing + or # require
whole tokens. Thus C, C++ and C# remain distinct, and 4 cannot match 40.
Longer terms also allow prefixes and substrings. A query can match a suffix,
a folder alone or a combination of a folder and a name.

Lower rank wins in this order.

1. Literal full name, then literal stem after normalization.
2. Contiguous whole tokens in order, then whole tokens in any order.
3. Prefixes at the start, then other matching prefixes, then substrings.
4. Remaining terms in the immediate parent, then anywhere in the folder path.

Ties use shorter names, folded names and finally original paths. A shorter
name can win an ambiguous query even if a different file was intended. Add
another clue or filter. Equal normalized names never collapse distinct paths.

## Document queries

`hintleaf search "Cloud Architecture" --content --passages 2` requires a
content-enabled index. It looks for a consecutive phrase of normalized tokens
inside one passage. Quotes, OR, NOT and wildcards cannot introduce FTS syntax.
A punctuation-only query without tokens is rejected. No stemming, translation
or semantic expansion occurs.

Each verified path gets one result. By default it shows the first matching
passage and the number of additional matching passages. Increase `--passages`
to inspect more. A passage contributes its first occurrence. Results are in
stable digest, extractor and path order, without advanced relevance scoring.
The engine verifies a content fingerprint for each physical source before
returning cached text. Hard links to an already verified snapshot in the same
query still require independent path, permission and open-file checks. Other
copies are hashed separately. No hash result bypasses the next query.

Ctrl+C requests cancellation. Exit codes are 0 for a completed command
(including no matches), 1 for operational failures, 2 for argument errors
and 130 for cancellation. Stale matches and document warnings are reported
separately. A blocked OS call must return before cancellation can finish.

## Ranked retrieval in 0.3

Use `hintleaf search "cloud design" --scope combined --explain`. The indexed
scopes are `filename` (no folders), `path` (names and folders), `heading`,
`document` (headings and body) and `combined`. The original unscoped name
search, direct `--root` scans and literal `--content` behavior are unchanged.

FTS5 intersects quoted terms, then Python requires every query token, including
repeats, inside one block. A block is a heading, text paragraph, Word paragraph
or PDF page. Heading-only search tests heading text itself. Parent headings
supply context, without contributing extra query terms. A stack pops sections
at the same or deeper level before a new heading enters.

Exact filename or stem leads combined results. Then come exact phrases in
titles, headings, body and filenames. All-term heading and body matches follow,
then weaker name and path matches. Within a structural category the smallest
number of intervening words wins, then FTS5 BM25, name length, normalized
name and original path. Scores are relative ordering evidence. A matching
path appears once. Strong filename evidence survives a weaker body match,
and the body excerpt remains available. Independent paths are always checked,
even when the same stored document can reuse structural evidence. `--passages` bounds selected excerpts, which can collapse
when repeated. Very long spans show separated original tokens with ellipses.
The hierarchy and line describe the best match. Use `--highlight` for brackets
around matching whole tokens. `--json` emits original strings and structured
fields without timing lines. Treat exported JSON as private.

Structural search checks live authorization and SHA-256 before building
excerpts. Broad queries may require many reads. Combined mode remembers
matching paths for deduplication. The top results use bounded selection,
while passage text and token windows cost work proportional to candidate
text for a bounded query. If no hits appear, check `index status`, refresh,
check consent and try fewer terms or a supported format.
