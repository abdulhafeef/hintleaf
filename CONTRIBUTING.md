# Contributing to Hintleaf

Start with the [development installation](README.md#installation).
Discuss changes to the scan scope, privacy model or public interfaces before
a large implementation.

Keep engine code independent of the terminal. Add a regression test for
each bug fix. Use synthetic files under pytest's `tmp_path` fixture and
simulate permission failures when operating system permissions vary.
Avoid personal filenames, document contents and local absolute paths in
examples, logs and test fixtures.

Run `python -m pytest`, `ruff check .` and `ruff format --check .`.
For traversal or hashing changes, repeat the
[synthetic benchmark](docs/benchmarks.md) and describe
the machine and workload. Keep changes focused and include relevant tests
and documentation. Explain observable behavior and any platform limitations.

Install `'.[dev,documents]'` to exercise the PDF tests. Run
`coverage run --source=hintleaf -m pytest` and `coverage report -m` for
in-process statement coverage. Worker and CLI subprocesses run independently.
Use a temporary `HINTLEAF_INDEX` for manual experiments. Test both direct and
indexed retrieval after ranker changes. Include stale files, root overlap,
interrupted updates and metadata-only access in storage regressions.

Run `python benchmarks/academic.py` for structural retrieval. Never use real
Trash in tests. Inject temporary locations and generate metadata. Test changes
to sync with bounded stop events, failed traversals and a concurrent reader.
Cover both successful migration and rollback when editing the schema.

The CI matrix uses document-enabled Linux jobs on Python 3.12–3.14, Windows
and macOS on 3.14, plus a core-only Linux 3.12 job with development tools.
The latter also checks formatting and lint. The workflow runs on push and
pull requests with read-only repository permission and no artifact upload.

For watcher changes, check forced polling and native delivery on a supported
Linux volume, including overflow and missed-event simulations. Run
`python benchmarks/monitor.py 10000` on synthetic data. Keep
`benchmarks/heldout.py` separate from the development queries. Report weak
queries without changing labels. CI checks FTS5 and optional PDF availability
before the suite. Validate workflow syntax locally with `actionlint`.
