import sys

from hintleaf.storage.database import location


def test_location(tmp_path, index_path, monkeypatch):
    assert location() == index_path
    if sys.platform.startswith("linux"):
        monkeypatch.delenv("HINTLEAF_INDEX")
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        assert location() == tmp_path / "hintleaf/index.sqlite3"
