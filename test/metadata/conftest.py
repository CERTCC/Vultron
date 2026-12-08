"""Session-scoped fixtures shared across test/metadata/ sub-packages."""

from __future__ import annotations

from pathlib import Path

import pytest

from test.metadata._origin_repos import Repos, make_origin_repos
from vultron.metadata.specs.registry import SpecRegistry, load_registry

_SPECS_DIR = Path(__file__).parents[2] / "specs"


@pytest.fixture(scope="session")
def real_registry() -> SpecRegistry:
    """Load the actual specs/ directory once for the entire test session."""
    return load_registry(_SPECS_DIR)


@pytest.fixture
def origin_repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repos:
    """An ``origin`` with a ``seed`` clone and a ``work`` clone (#6866)."""
    return make_origin_repos(tmp_path, monkeypatch)
