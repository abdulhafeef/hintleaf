# Contributing to Hintleaf

Start with the [development installation](README.md#local-installation).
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
