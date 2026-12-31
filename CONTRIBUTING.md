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
[synthetic benchmark](docs/architecture.md#synthetic-benchmark) and describe
the machine and workload. Keep changes focused and include relevant tests
and documentation. Explain observable behavior and any platform limitations.
