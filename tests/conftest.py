"""Keep even CLI subprocesses away from personal indexes."""

import pytest


@pytest.fixture(autouse=True)
def index_path(tmp_path):
    path = tmp_path / "state" / "hintleaf.sqlite3"
    # Keep isolation independent of tests restoring their own mocks.
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("HINTLEAF_INDEX", str(path))
        yield path


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "samples"
    root.mkdir()
    return root
