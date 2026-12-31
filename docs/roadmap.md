# Development roadmap

Only the first phase is implemented. Later phases describe proposed work,
with priorities subject to user feedback and hardware measurements.

1. **0.1 foundation, implemented** — Read-only metadata scanning, opt-in
   duplicate reports, temporary CLI, synthetic tests and performance baseline.
2. **In-memory retrieval** — Search names and path components. Test Unicode
   normalization, Kannada and English queries, ranking and cancellation.
   Build a small synthetic set of remembered clues with expected results.
3. **Local indexing** — Define retention, exclusions and removal controls
   before persisting metadata. Add incremental updates, rename handling,
   monitoring and reconciliation after missed events.
4. **Document retrieval** — Start with plain text, then headings, PDF pages,
   previews and original figure discovery. Evaluate OCR separately on scans.
5. **Desktop experience** — Add folder selection, progress, keyboard navigation,
   previews and accessible English and Kannada interfaces. Test Windows,
   Linux and macOS filesystem behavior and installation.
6. **Rediscovery** — Evaluate forgotten-document suggestions, duplicate
   review and optional Trash search with explicit consent. Compare offline
   semantic retrieval against a simpler search baseline on modest hardware.

At each phase measure latency and memory, verify read-only behavior and keep
the default selection empty. Decide licensing before public distribution.
