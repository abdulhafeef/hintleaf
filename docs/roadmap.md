# Development roadmap

The first seven phases are implemented in the 0.3.0 working tree. Validation
so far covers synthetic collections on Linux. Later phases remain planned.

| Phase | Scope | Status |
| ---: | --- | --- |
| 1 | Foundation and file scanning | Implemented |
| 2 | Filename and path search | Implemented |
| 3 | SQLite database and indexing | Implemented |
| 4 | Document content extraction | Implemented for TXT, Markdown, selectable PDF and DOCX |
| 5 | Advanced heading and content search | Implemented, lexical |
| 6 | Automatic file synchronisation | Implemented, Linux notifications and polling fallback |
| 7 | Trash and missing-file management | Implemented, targeted Linux Trash checks |
| 8 | Desktop UI and UX | Planned |
| 9 | OCR and diagram discovery | Planned |
| 10 | Semantic search and applied AI | Planned |
| 11 | Performance and reliability validation | Planned |
| 12 | Cross-platform distribution and website | Planned |

CI is configured for Linux, Windows and macOS. Verify hosted runs before
claiming native support. Phase 8 remains pending approval.
