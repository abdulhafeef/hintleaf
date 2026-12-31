import signal
import subprocess
import sys

import pytest

from hintleaf import cli


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "hintleaf", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_help_version():
    assert "scan" in run("--help").stdout
    assert run("--version").stdout.strip() == "hintleaf 0.2.0"


@pytest.mark.parametrize("args", [(), ("scan",), ("scan", "")])
def test_requires_explicit_root(args):
    assert run(*args).returncode == 2


def test_multiple_roots_filters_and_preservation(tmp_path):
    paths = []
    for name in ("folder one", "folder two"):
        folder = tmp_path / name
        folder.mkdir()
        file = folder / "doc.txt"
        file.write_bytes(b"test")
        paths.append(file)
        (folder / "skip.tmp").touch()

    def snapshot():
        return {
            p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
            for p in tmp_path.rglob("*")
            if p.is_file()
        }

    before = snapshot()
    result = run("scan", *(p.parent for p in paths), "--ext", "TXT", "--duplicates")
    assert result.returncode == 0
    assert "Directories scanned: 2" in result.stdout
    assert "Files discovered: 4" in result.stdout
    assert "Files processed (metadata): 2" in result.stdout
    assert "Files skipped: 2" in result.stdout
    assert "Duplicate content groups: 1" in result.stdout
    assert all(p.parent.name in result.stdout for p in paths)
    assert snapshot() == before


def test_partial_failure(tmp_path):
    (tmp_path / "private-name").touch()
    result = run("scan", tmp_path, tmp_path / "missing")
    assert result.returncode == 1
    assert "missing" in result.stderr
    assert "private-name" not in result.stdout
    assert "Files discovered: 1" in result.stdout
    assert "Files hashed" not in result.stdout


def test_interrupt_restores_handler(tmp_path, monkeypatch, capsys):
    original = signal.getsignal(signal.SIGINT)
    scan = cli.scan

    def interrupt(*args, **kwargs):
        signal.raise_signal(signal.SIGINT)
        return scan(*args, **kwargs)

    monkeypatch.setattr(cli, "scan", interrupt)
    assert cli.main(["scan", str(tmp_path)]) == 130
    assert "cancelled" in capsys.readouterr().err
    assert signal.getsignal(signal.SIGINT) == original
