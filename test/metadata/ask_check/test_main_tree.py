#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""The premise checker reads ``origin/main``, never a working tree (#6866)."""

from __future__ import annotations

from pathlib import Path

import pytest

from test.metadata._git_repo import git, head_sha
from test.metadata._origin_repos import Repos
from vultron.metadata.planning.ask_check import main_tree
from vultron.metadata.planning.ask_check.main_tree import (
    MainTreeError,
    main_snapshot,
)


def test_the_snapshot_holds_origin_main_not_a_stale_checkout(
    origin_repos: Repos,
) -> None:
    # The launch checkout is behind main and has a local edit; neither shows.
    new = origin_repos.push_new_commit("merged.txt")
    (origin_repos.work / "tracked.txt").write_text("local edit\n")
    with main_snapshot(origin_repos.work) as tree:
        assert tree.revision == new
        assert (tree.path / "merged.txt").read_text() == "merged.txt"
        assert (tree.path / "tracked.txt").read_text() == "one\n"
        assert tree.warning is None
        path = tree.path
    assert not path.exists()
    assert not (origin_repos.work / "merged.txt").exists()


def test_the_snapshot_reads_main_from_a_branch_checkout(
    origin_repos: Repos,
) -> None:
    git(origin_repos.work, "switch", "-q", "-c", "task/x")
    (origin_repos.work / "branch-only.txt").write_text("x")
    with main_snapshot(origin_repos.work) as tree:
        assert tree.revision == head_sha(origin_repos.seed)
        assert not (tree.path / "branch-only.txt").exists()


def test_a_failed_fetch_uses_the_known_origin_main_and_says_so(
    origin_repos: Repos, tmp_path: Path
) -> None:
    git(
        origin_repos.work,
        "remote",
        "set-url",
        "origin",
        str(tmp_path / "gone"),
    )
    with main_snapshot(origin_repos.work) as tree:
        assert tree.revision == head_sha(origin_repos.seed)
        assert tree.warning is not None
        assert "could not fetch origin/main" in tree.warning


def test_no_origin_main_is_an_error_not_a_fallback(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    with pytest.raises(MainTreeError, match="origin/main"):
        with main_snapshot(tmp_path):
            pass  # pragma: no cover - the snapshot is never made


def test_a_failed_git_archive_is_an_error_naming_git(
    origin_repos: Repos, tmp_path: Path
) -> None:
    with pytest.raises(MainTreeError, match=r"git archive .*not a tree"):
        main_tree._unpack(origin_repos.work, "0" * 40, tmp_path)


def test_a_tar_that_cannot_be_read_is_an_error(
    origin_repos: Repos, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> object:
        raise main_tree.tarfile.ReadError("truncated")

    monkeypatch.setattr(main_tree.tarfile, "open", broken)
    with pytest.raises(MainTreeError, match=r"cannot unpack .*truncated"):
        main_tree._unpack(
            origin_repos.work, head_sha(origin_repos.seed), tmp_path
        )
