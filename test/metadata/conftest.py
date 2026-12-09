"""Session-scoped fixtures shared across test/metadata/ sub-packages."""

from __future__ import annotations

from pathlib import Path

import pytest

from test.metadata._origin_repos import Repos, make_origin_repos
from vultron.metadata.specs.registry import SpecRegistry, load_registry
from vultron.metadata.text_cache import CACHE_DIR_ENV

_SPECS_DIR = Path(__file__).parents[2] / "specs"


@pytest.fixture(scope="session")
def real_registry() -> SpecRegistry:
    """Load the actual specs/ directory once for the entire test session."""
    return load_registry(_SPECS_DIR)


@pytest.fixture
def origin_repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repos:
    """An ``origin`` with a ``seed`` clone and a ``work`` clone (#6866)."""
    return make_origin_repos(tmp_path, monkeypatch)


@pytest.fixture
def empty_text_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty on-disk text cache, so no test writes into the host's (#7036).

    A module whose tests index synthetic test files through
    ``index_test_file`` opts in with
    ``pytestmark = pytest.mark.usefixtures("empty_text_cache")``.
    """
    cache = tmp_path / "text-cache"
    monkeypatch.setenv(CACHE_DIR_ENV, str(cache))
    return cache
