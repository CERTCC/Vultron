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
"""An ``origin`` with two clones, for tests of what follows ``origin/main``.

``seed`` pushes new commits to ``origin``; ``work`` plays the launch checkout
(#6866). Git reads a fixed throwaway config, so no host setting (signing or
default branch) reaches the tests.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from test.metadata._git_repo import commit_all, git, head_sha


@dataclass(frozen=True)
class Repos:
    origin: Path
    seed: Path
    work: Path

    def push_new_commit(self, name: str = "new.txt") -> str:
        (self.seed / name).write_text(name)
        commit_all(self.seed, f"add {name}")
        git(self.seed, "push", "-q", "origin", "main")
        return head_sha(self.seed)


def make_origin_repos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Repos:
    """Build ``origin``, ``seed`` and ``work`` under *tmp_path*, ``main`` pushed once."""
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text(
        "[user]\n\tname = t\n\temail = t@example.org\n"
        "[commit]\n\tgpgsign = false\n[init]\n\tdefaultBranch = main\n"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    origin, seed, work = (tmp_path / n for n in ("origin.git", "seed", "work"))
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(seed))
    (seed / "tracked.txt").write_text("one\n")
    commit_all(seed, "first")
    git(seed, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(origin), str(work))
    return Repos(origin, seed, work)
