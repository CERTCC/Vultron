"""Every review-queue test runs against a temporary store, never the shared volume."""

from __future__ import annotations

from pathlib import Path

import pytest

from vultron.metadata.planning.review_queue.store import STORE_DIR_ENV


@pytest.fixture(autouse=True)
def _temporary_store_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    # A test that forgets to pass a store still never touches
    # /home/vscode/.data: the default directory points here.
    root = tmp_path / "store"
    monkeypatch.setenv(STORE_DIR_ENV, str(root))
    return root
